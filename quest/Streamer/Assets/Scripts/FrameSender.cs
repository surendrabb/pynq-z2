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
    /// Splits one JPEG frame into MTU-sized UDP datagrams.
    ///
    /// Header, little-endian, 28 bytes:
    ///   0  u32  magic       0x31465351 ("QSF1")
    ///   4  u16  frameId     wraps at 65536
    ///   6  u16  chunkIndex
    ///   8  u16  chunkCount
    ///  10  u16  payloadLen
    ///  12  u32  frameBytes
    ///  16  u16  width
    ///  18  u16  height
    ///  20  u32  sendMs      Environment.TickCount, for relative latency only
    ///  24  u8   quality
    ///  25  u8   fps
    ///  26  u16  reserved
    /// </summary>
    public sealed class FrameSender : IDisposable
    {
        public const int HeaderSize = 28;
        public const int Magic = 0x31465351;
        const int PayloadPerChunk = 1400 - HeaderSize;

        readonly UdpClient _udp = new UdpClient();
        IPEndPoint _target;
        ushort _frameId;

        public long FramesSent { get; private set; }
        public long DatagramsSent { get; private set; }
        public long BytesSent { get; private set; }
        public string LastError { get; private set; }

        public FrameSender(string host, int port)
        {
            _target = new IPEndPoint(IPAddress.Parse(host), port);
            _udp.Client.SendBufferSize = 1 << 20;
            try
            {
                // Keep datagrams on the Wi-Fi path only; the bench NIC has no route to 192.168.8.0/24.
                _udp.Client.SendTimeout = 200;
            }
            catch (Exception e)
            {
                LastError = e.Message;
            }
        }

        public void Retarget(string host, int port)
        {
            _target = new IPEndPoint(IPAddress.Parse(host), port);
        }

        /// <returns>datagram count, or -1 on error.</returns>
        public int SendFrame(byte[] jpeg, int width, int height, int quality, int fps)
        {
            int frameBytes = jpeg.Length;
            int chunkCount = (frameBytes + PayloadPerChunk - 1) / PayloadPerChunk;
            if (chunkCount > ushort.MaxValue) return -1;

            ushort id = ++_frameId;
            // wall-clock ms so the receiver can report end-to-end lag against its own clock
            uint sendMs = (uint)(DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() & 0xFFFFFFFF);
            var datagram = new byte[HeaderSize + PayloadPerChunk];

            try
            {
                for (int i = 0; i < chunkCount; i++)
                {
                    int offset = i * PayloadPerChunk;
                    int payloadLen = Math.Min(PayloadPerChunk, frameBytes - offset);

                    var span = datagram.AsSpan();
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

                    Buffer.BlockCopy(jpeg, offset, datagram, HeaderSize, payloadLen);
                    _udp.Send(datagram, HeaderSize + payloadLen, _target);
                    DatagramsSent++;
                }
            }
            catch (Exception e)
            {
                LastError = e.Message;
                return -1;
            }

            FramesSent++;
            BytesSent += frameBytes;
            return chunkCount;
        }

        public void Dispose() => _udp.Dispose();
    }
}
