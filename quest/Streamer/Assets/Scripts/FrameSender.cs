using System;
using System.Buffers.Binary;
using System.Diagnostics;
using System.Net;
using System.Net.Sockets;
using UnityEngine;
using Debug = UnityEngine.Debug;

namespace Bench.Stream
{
    /// <summary>
    /// Splits one JPEG frame into MTU-sized records and sends them, over UDP
    /// (Wi-Fi) or TCP (USB, via `adb reverse tcp:PORT tcp:PORT`).
    ///
    /// Header, little-endian, 28 bytes — identical on both transports:
    ///   0  u32  magic       0x31465351 ("QSF1")
    ///   4  u16  frameId     wraps at 65536
    ///   6  u16  chunkIndex
    ///   8  u16  chunkCount
    ///  10  u16  payloadLen
    ///  12  u32  frameBytes
    ///  16  u16  width
    ///  18  u16  height
    ///  20  u32  sendMs      wall clock ms, for relative latency only
    ///  24  u8   quality
    ///  25  u8   fps
    ///  26  u16  reserved
    ///
    /// Over TCP the records concatenate and the length field frames them, so the
    /// receiver parses both transports with the same code. TCP is the preferred
    /// transport: ordered, no chunk loss, no airtime.
    /// </summary>
    public sealed class FrameSender : IDisposable
    {
        public const int HeaderSize = 28;
        public const int Magic = 0x31465351;
        const int PayloadPerChunk = 1400 - HeaderSize;
        const float ReconnectS = 0.5f;

        readonly bool _tcp;
        readonly UdpClient _udp;
        TcpClient _client;
        NetworkStream _stream;
        IPEndPoint _target;
        ushort _frameId;
        float _nextConnect;
        readonly byte[] _record = new byte[HeaderSize + PayloadPerChunk];

        public long FramesSent { get; private set; }
        public long DatagramsSent { get; private set; }
        public long BytesSent { get; private set; }
        public long ConnectAttempts { get; private set; }
        public string LastError { get; private set; }
        public bool Connected => _tcp ? _stream != null : true;

        /// <param name="transport">"tcp" or anything else for udp</param>
        public FrameSender(string host, int port, string transport = "udp")
        {
            _tcp = string.Equals(transport, "tcp", StringComparison.OrdinalIgnoreCase);
            _target = new IPEndPoint(IPAddress.Parse(host), port);
            try
            {
                if (_tcp)
                {
                    // dial now; failures are retried from SendFrame on a timer
                    TryConnect(true);
                }
                else
                {
                    _udp = new UdpClient();
                    _udp.Client.SendBufferSize = 1 << 20;
                    // Keep datagrams on the Wi-Fi path only; the bench NIC has no
                    // route to 192.168.8.0/24.
                    _udp.Client.SendTimeout = 200;
                }
            }
            catch (Exception e)
            {
                LastError = e.Message;
            }
        }

        public void Retarget(string host, int port)
        {
            _target = new IPEndPoint(IPAddress.Parse(host), port);
            if (_tcp) Close();
        }

        void Close()
        {
            try { _stream?.Dispose(); } catch (Exception) { }
            try { _client?.Close(); } catch (Exception) { }
            _stream = null;
            _client = null;
        }

        bool TryConnect(bool force)
        {
            if (!force && Time.unscaledTime < _nextConnect) return false;
            _nextConnect = Time.unscaledTime + ReconnectS;
            ConnectAttempts++;
            try
            {
                Close();
                _client = new TcpClient();
                _client.NoDelay = true;
                _client.SendTimeout = 500;
                _client.Connect(_target);
                _stream = _client.GetStream();
                _stream.WriteTimeout = 500;
                Debug.Log($"[stream] tcp connected {_target}");
                LastError = null;
                return true;
            }
            catch (Exception e)
            {
                LastError = e.Message;
                Close();
                return false;
            }
        }

        /// <returns>chunk count, or -1 on error / not connected.</returns>
        public int SendFrame(byte[] jpeg, int width, int height, int quality, int fps)
        {
            if (_tcp && _stream == null && !TryConnect(false)) return -1;

            int frameBytes = jpeg.Length;
            int chunkCount = (frameBytes + PayloadPerChunk - 1) / PayloadPerChunk;
            if (chunkCount > ushort.MaxValue) return -1;

            ushort id = ++_frameId;
            // wall-clock ms so the receiver can report end-to-end lag against its own clock
            uint sendMs = (uint)(DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() & 0xFFFFFFFF);

            try
            {
                for (int i = 0; i < chunkCount; i++)
                {
                    int offset = i * PayloadPerChunk;
                    int payloadLen = Math.Min(PayloadPerChunk, frameBytes - offset);

                    var span = _record.AsSpan();
                    BinaryPrimitives.WriteInt32LittleEndian(span, Magic);
                    BinaryPrimitives.WriteUInt16LittleEndian(span.Slice(4), id);
                    BinaryPrimitives.WriteUInt16LittleEndian(span.Slice(6), (ushort)i);
                    BinaryPrimitives.WriteUInt16LittleEndian(span.Slice(8), (ushort)chunkCount);
                    BinaryPrimitives.WriteUInt16LittleEndian(span.Slice(10), (ushort)payloadLen);
                    BinaryPrimitives.WriteInt32LittleEndian(span.Slice(12), frameBytes);
                    BinaryPrimitives.WriteUInt16LittleEndian(span.Slice(16), (ushort)width);
                    BinaryPrimitives.WriteUInt16LittleEndian(span.Slice(18), (ushort)height);
                    BinaryPrimitives.WriteInt32LittleEndian(span.Slice(20), (int)sendMs);
                    span[24] = (byte)quality;
                    span[25] = (byte)fps;
                    BinaryPrimitives.WriteUInt16LittleEndian(span.Slice(26), 0);

                    Buffer.BlockCopy(jpeg, offset, _record, HeaderSize, payloadLen);

                    if (_tcp)
                        _stream.Write(_record, 0, HeaderSize + payloadLen);
                    else
                        _udp.Send(_record, HeaderSize + payloadLen, _target);
                    DatagramsSent++;
                }
            }
            catch (Exception e)
            {
                LastError = e.Message;
                if (_tcp) Close();
                return -1;
            }

            FramesSent++;
            BytesSent += frameBytes;
            return chunkCount;
        }

        public void Dispose()
        {
            Close();
            _udp?.Dispose();
        }
    }
}
