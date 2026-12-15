using System;
using NUnit.Framework;

namespace Bench.Protocol.Tests
{
    /// <summary>
    /// Byte-identity test against the golden packet emitted by
    /// tests/test_protocol.py and already verified against common/protocol.h.
    /// The golden file is the shared contract; C# must match it exactly.
    /// </summary>
    public class ProtocolTests
    {
        // frame 0x0BADC0DE, t=1700000000000000000, status=fault, classes
        // 3,11,42,0,7, logits -32768,-1,0,256,32767
        private const string Golden =
            "a5d10103dec0ad0b00002a36fe9c97170105030b2a00070080ffff00000001ff7f0000008ea71ce3";

        private static Protocol.Result Sample()
        {
            var r = new Protocol.Result
            {
                ChannelId = Protocol.ChannelC,
                FrameId = 0x0BADC0DE,
                SendNs = 1700000000000000000UL,
                Status = Protocol.StatusFault,
            };
            r.ClassIds = new byte[] { 3, 11, 42, 0, 7 };
            r.LogitsQ = new short[] { -32768, -1, 0, 256, 32767 };
            return r;
        }

        [Test]
        public void EncodesToGoldenBytes()
        {
            byte[] buf = Protocol.Encode(Sample());
            Assert.AreEqual(Protocol.Size, buf.Length);
            Assert.AreEqual(Golden, BitConverter.ToString(buf).Replace("-", "").ToLowerInvariant());
        }

        [Test]
        public void RoundTrips()
        {
            var back = Protocol.Decode(Protocol.Encode(Sample()));
            Assert.AreEqual(Protocol.ChannelC, back.ChannelId);
            Assert.AreEqual(0x0BADC0DEu, back.FrameId);
            Assert.AreEqual(1700000000000000000UL, back.SendNs);
            Assert.AreEqual(Protocol.StatusFault, back.Status);
            CollectionAssert.AreEqual(new byte[] { 3, 11, 42, 0, 7 }, back.ClassIds);
            CollectionAssert.AreEqual(new short[] { -32768, -1, 0, 256, 32767 }, back.LogitsQ);
        }

        [Test]
        public void RejectsCorruption()
        {
            byte[] buf = Protocol.Encode(Sample());
            buf[20] ^= 0x01;
            Assert.Throws<ArgumentException>(() => Protocol.Decode(buf));
        }

        [Test]
        public void RejectsWrongLength()
        {
            Assert.Throws<ArgumentException>(() => Protocol.Decode(new byte[39]));
            Assert.Throws<ArgumentException>(() => Protocol.Decode(new byte[41]));
        }

        [Test]
        public void QuantisesAndSaturates()
        {
            Assert.AreEqual(384, Protocol.QuantiseLogit(1.5));
            Assert.AreEqual(-384, Protocol.QuantiseLogit(-1.5));
            Assert.AreEqual(short.MaxValue, Protocol.QuantiseLogit(1000.0));
            Assert.AreEqual(short.MinValue, Protocol.QuantiseLogit(-1000.0));
        }
    }
}
