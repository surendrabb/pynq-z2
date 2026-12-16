using System;
using UnityEngine;

namespace Bench.Stream
{
    /// <summary>
    /// Receiver address and capture knobs. Launch-time intent extras win over
    /// saved values, which win over the defaults:
    ///   adb shell am start -n com.ieee.bench.passthroughstream/.MainActivity \
    ///       --es host 192.168.8.7 --ei port 9100 --ei fps 10
    /// </summary>
    public static class StreamConfig
    {
        const string KTransport = "stream.transport";
        const string KHost = "stream.host";
        const string KPort = "stream.port";
        const string KFps = "stream.fps";
        const string KQuality = "stream.quality";
        const string KWidth = "stream.width";
        const string KHeight = "stream.height";

        public static string Transport { get; private set; } = "udp";
        public static string Host { get; private set; } = "192.168.8.7";
        public static int Port { get; private set; } = 9100;
        public static int Fps { get; private set; } = 10;
        public static int Quality { get; private set; } = 75;
        public static int Width { get; private set; } = 1280;
        public static int Height { get; private set; } = 720;

        public static bool Loaded { get; private set; }

        public static void Load()
        {
            if (Loaded) return;

            Transport = PlayerPrefs.GetString(KTransport, Transport);
            Host = PlayerPrefs.GetString(KHost, Host);
            Port = PlayerPrefs.GetInt(KPort, Port);
            Fps = PlayerPrefs.GetInt(KFps, Fps);
            Quality = PlayerPrefs.GetInt(KQuality, Quality);
            Width = PlayerPrefs.GetInt(KWidth, Width);
            Height = PlayerPrefs.GetInt(KHeight, Height);

#if UNITY_ANDROID && !UNITY_EDITOR
            try
            {
                using var unityPlayer = new AndroidJavaClass("com.unity3d.player.UnityPlayer");
                using var activity = unityPlayer.GetStatic<AndroidJavaObject>("currentActivity");
                using var intent = activity.Call<AndroidJavaObject>("getIntent");
                string transport = intent.Call<string>("getStringExtra", "transport");
                if (!string.IsNullOrEmpty(transport)) Transport = transport;
                string host = intent.Call<string>("getStringExtra", "host");
                if (!string.IsNullOrEmpty(host)) Host = host;
                Port = ExtraInt(intent, "port", Port);
                Fps = ExtraInt(intent, "fps", Fps);
                Quality = ExtraInt(intent, "quality", Quality);
                Width = ExtraInt(intent, "width", Width);
                Height = ExtraInt(intent, "height", Height);
            }
            catch (Exception e)
            {
                Debug.LogWarning("intent extras unavailable: " + e.Message);
            }
#endif

            Port = Mathf.Clamp(Port, 1, 65535);
            Fps = Mathf.Clamp(Fps, 1, 60);
            Quality = Mathf.Clamp(Quality, 30, 95);
            Width = Mathf.Clamp(Width, 320, 1920);
            Height = Mathf.Clamp(Height, 240, 1080);

            PlayerPrefs.SetString(KTransport, Transport);
            PlayerPrefs.SetString(KHost, Host);
            PlayerPrefs.SetInt(KPort, Port);
            PlayerPrefs.SetInt(KFps, Fps);
            PlayerPrefs.SetInt(KQuality, Quality);
            PlayerPrefs.SetInt(KWidth, Width);
            PlayerPrefs.SetInt(KHeight, Height);
            PlayerPrefs.Save();

            Loaded = true;
            Debug.Log($"stream config {Transport} {Host}:{Port} {Width}x{Height} @{Fps}fps q{Quality}");
        }

#if UNITY_ANDROID && !UNITY_EDITOR
        static int ExtraInt(AndroidJavaObject intent, string key, int fallback)
        {
            int v = intent.Call<int>("getIntExtra", key, fallback);
            return v;
        }
#endif
    }
}
