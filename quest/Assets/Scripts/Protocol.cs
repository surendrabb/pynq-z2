using System;
using System.Buffers.Binary;

namespace Bench.Protocol
{
    /// <summary>
    /// Result packet, little-endian, 40 bytes. Must stay byte-identical to
    /// common/protocol.py and common/protocol.h. crc32 covers the first 36 bytes.
    /// Built by hand rather than with a marshalled struct so layout cannot drift.
    /// </summary>
    public static class Protocol
    {
        public const ushort Magic = 0xD1A5;
        public const byte Version = 1;
        public const int K = 5;
        public const int Size = 40;
        public const int CrcOffset = 36;

        public const byte ChannelA = 1, ChannelB = 2, ChannelC = 3, ChannelD = 4;
        public const byte StatusOk = 0, StatusFault = 1;

        public sealed class Result
        {
            public byte ChannelId;
            public uint FrameId;
            public ulong SendNs;
            public byte Status;
            public byte[] ClassIds = new byte[K];
            public short[] LogitsQ = new short[K];
        }

        public static uint Crc32(ReadOnlySpan<byte> data)
        {
            uint crc = 0xFFFFFFFFu;
            foreach (byte b in data)
            {
                crc ^= b;
                for (int i = 0; i < 8; i++)
                    crc = (crc >> 1) ^ (0xEDB88320u & (uint)(-(int)(crc & 1u)));
            }
            return ~crc;
        }

        public static byte[] Encode(Result r)
        {
            var buf = new byte[Size];
            BinaryPrimitives.WriteUInt16LittleEndian(buf.AsSpan(0), Magic);
            buf[2] = Version;
            buf[3] = r.ChannelId;
            BinaryPrimitives.WriteUInt32LittleEndian(buf.AsSpan(4), r.FrameId);
            BinaryPrimitives.WriteUInt64LittleEndian(buf.AsSpan(8), r.SendNs);
            buf[16] = r.Status;
            buf[17] = K;
            for (int i = 0; i < K; i++) buf[18 + i] = r.ClassIds[i];
            for (int i = 0; i < K; i++)
                BinaryPrimitives.WriteInt16LittleEndian(buf.AsSpan(23 + 2 * i), r.LogitsQ[i]);
            // 33..35 are the pad
            BinaryPrimitives.WriteUInt32LittleEndian(buf.AsSpan(CrcOffset), Crc32(buf.AsSpan(0, CrcOffset)));
            return buf;
        }

        public static Result Decode(ReadOnlySpan<byte> buf)
        {
            if (buf.Length != Size) throw new ArgumentException("bad length");
            uint want = BinaryPrimitives.ReadUInt32LittleEndian(buf.Slice(CrcOffset));
            if (Crc32(buf.Slice(0, CrcOffset)) != want) throw new ArgumentException("crc mismatch");
            if (BinaryPrimitives.ReadUInt16LittleEndian(buf) != Magic) throw new ArgumentException("bad magic");
            if (buf[2] != Version) throw new ArgumentException("bad version");

            var r = new Result
            {
                ChannelId = buf[3],
                FrameId = BinaryPrimitives.ReadUInt32LittleEndian(buf.Slice(4)),
                SendNs = BinaryPrimitives.ReadUInt64LittleEndian(buf.Slice(8)),
                Status = buf[16],
            };
            for (int i = 0; i < K; i++) r.ClassIds[i] = buf[18 + i];
            for (int i = 0; i < K; i++)
                r.LogitsQ[i] = BinaryPrimitives.ReadInt16LittleEndian(buf.Slice(23 + 2 * i));
            return r;
        }

        public static short QuantiseLogit(double v)
        {
            long q = (long)Math.Round(v * 256.0);
            return (short)Math.Clamp(q, short.MinValue, short.MaxValue);
        }
    }
}
