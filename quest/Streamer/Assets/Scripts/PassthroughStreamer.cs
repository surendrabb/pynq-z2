using System;
using Meta.XR;
using Unity.Collections;
using UnityEngine;
using UnityEngine.Android;
using UnityEngine.Experimental.Rendering;
using Debug = UnityEngine.Debug;

namespace Bench.Stream
{
    /// <summary>
    /// Grabs the headset RGB passthrough camera (Quest 3 left eye), JPEG-encodes it
    /// and hands it to FrameSender. One encode per interval, no queue: if the encode
    /// is slower than the interval the effective rate simply drops.
    /// </summary>
    [DefaultExecutionOrder(-90)]
    public sealed class PassthroughStreamer : MonoBehaviour
    {
        const string CameraPermission = "horizonos.permission.HEADSET_CAMERA";

        public PassthroughCameraAccess Camera;

        FrameSender _sender;
        Texture2D _tex2d;
        Color32[] _rowTemp;
        float _nextSendTime;
        float _nextLogTime;
        float _nextCameraAttempt;
        float _stallDeadline;
        System.DateTime _lastTimestamp;
        public int CameraStartAttempts { get; private set; }
        float _measuredFps;
        int _measuredFrames;
        float _measureWindowEnd;

        public string Status { get; private set; } = "starting";
        public bool Streaming => _sender != null && Camera != null && Camera.IsPlaying;
        public int LastJpegBytes { get; private set; }
        public long FramesEncoded { get; private set; }
        public long EncodeFailures { get; private set; }

        void Awake()
        {
            Debug.Log("[stream] awake");
            StreamConfig.Load();

            if (Camera == null) Camera = GetComponent<PassthroughCameraAccess>();
            if (Camera == null)
            {
                Status = "no PassthroughCameraAccess component";
                Debug.LogError("[stream] " + Status);
                return;
            }

            RequestPermission();
            ApplyResolution();
            _nextCameraAttempt = Time.unscaledTime + 2f;
            Debug.Log($"[stream] camera component configured {StreamConfig.Width}x{StreamConfig.Height}");

            try
            {
                _sender = new FrameSender(StreamConfig.Host, StreamConfig.Port, StreamConfig.Transport);
                Debug.Log($"[stream] sender ready {StreamConfig.Transport} {StreamConfig.Host}:{StreamConfig.Port}");
            }
            catch (Exception e)
            {
                Status = "sender: " + e.Message;
                Debug.LogError("[stream] sender failed: " + e);
            }

            _measureWindowEnd = Time.unscaledTime + 2f;
        }

        void ApplyResolution()
        {
            // RequestedResolution is only read while the component starts up, so leave it
            // disabled here and let TryStartCamera() bring it up once the XR session is live.
            Camera.enabled = false;
            Camera.RequestedResolution = new Vector2Int(StreamConfig.Width, StreamConfig.Height);
            Camera.MaxFramerate = StreamConfig.Fps;
        }

        /// <summary>
        /// Play() fails if the camera device is still being torn down (session start, resume,
        /// a previous attempt). Retry on a timer instead of giving up.
        /// </summary>
        void TryStartCamera()
        {
            if (Time.unscaledTime < _nextCameraAttempt) return;
            _nextCameraAttempt = Time.unscaledTime + 3f;

            if (!Permission.HasUserAuthorizedPermission(CameraPermission))
            {
                RequestPermission();
                return;
            }

            if (Camera.enabled) Camera.enabled = false;
            Camera.RequestedResolution = new Vector2Int(StreamConfig.Width, StreamConfig.Height);
            Camera.MaxFramerate = StreamConfig.Fps;
            Camera.enabled = true;
            CameraStartAttempts++;
            Debug.Log($"[stream] camera start attempt {CameraStartAttempts}");
        }

        void RequestPermission()
        {
            if (Permission.HasUserAuthorizedPermission(CameraPermission)) return;
            var callbacks = new PermissionCallbacks();
            callbacks.PermissionGranted += _ => Debug.Log("camera permission granted");
            callbacks.PermissionDenied += _ => Debug.LogWarning("camera permission denied");
            Permission.RequestUserPermission(CameraPermission, callbacks);
        }

        void Start()
        {
            Debug.Log("[stream] start");
            StartCoroutine(Heartbeat());
        }

        System.Collections.IEnumerator Heartbeat()
        {
            while (true)
            {
                yield return new WaitForSecondsRealtime(2f);
                Debug.Log($"[hb] enabled={isActiveAndEnabled} camEnabled={(Camera ? Camera.enabled : false)} " +
                          $"playing={(Camera && Camera.IsPlaying)} res={(Camera ? Camera.CurrentResolution.ToString() : "-")} " +
                          $"ts={(Camera ? Camera.Timestamp.ToString("HH:mm:ss.fff") : "-")} frames={FramesEncoded} " +
                          $"fail={EncodeFailures} sender={(_sender != null)}");
            }
        }

        void OnDisable() => Debug.Log("[stream] OnDisable");

        void Update()
        {
            if (_sender == null || Camera == null) return;

            if (!Camera.IsPlaying)
            {
                Status = PassthroughCameraAccess.IsSupported
                    ? "camera idle (permission or session not ready)"
                    : "camera unsupported on this build/headset";
                TryStartCamera();
                if (Time.unscaledTime > _nextLogTime)
                {
                    _nextLogTime = Time.unscaledTime + 2f;
                    Debug.Log($"[stream] {Status} supported={PassthroughCameraAccess.IsSupported} " +
                              $"res={Camera.CurrentResolution} perm={Permission.HasUserAuthorizedPermission(CameraPermission)}");
                }
                return;
            }

            int w = Camera.CurrentResolution.x;
            int h = Camera.CurrentResolution.y;
            if (w <= 0 || h <= 0) return;
            if (_tex2d == null || _tex2d.width != w || _tex2d.height != h)
            {
                if (_tex2d != null) Destroy(_tex2d);
                _tex2d = new Texture2D(w, h, TextureFormat.RGBA32, false, false);
            }

            // The camera can report IsPlaying while its device has silently died, so trust
            // the image timestamp rather than a frame flag, and restart when it stalls.
            bool fresh = Camera.Timestamp != _lastTimestamp;
            _lastTimestamp = Camera.Timestamp;
            if (!fresh)
            {
                if (Time.unscaledTime > _stallDeadline)
                {
                    Status = "camera stalled, restarting";
                    Debug.LogWarning("[stream] camera stalled (no new timestamp), restarting");
                    _stallDeadline = Time.unscaledTime + 3f;
                    TryStartCamera();
                }
                return;
            }
            _stallDeadline = Time.unscaledTime + 3f;

            if (Time.unscaledTime < _nextSendTime) return;
            _nextSendTime = Time.unscaledTime + 1f / Mathf.Max(1, StreamConfig.Fps);

            try
            {
                // Read straight off the camera render texture. GetColors() in MRUK 201
                // hands back a 4x oversized buffer whose layout does not decode, so the
                // texture path is both correct and cheaper.
                Texture source = Camera.GetTexture();
                if (source == null)
                {
                    EncodeFailures++;
                    return;
                }

                var prev = RenderTexture.active;
                RenderTexture sourceRt = source as RenderTexture;
                RenderTexture.active = sourceRt;
                _tex2d.ReadPixels(new Rect(0, 0, w, h), 0, 0, false);
                RenderTexture.active = prev;
                _tex2d.Apply(false, false);

                byte[] jpeg = _tex2d.EncodeToJPG(StreamConfig.Quality);
                if (jpeg == null || jpeg.Length == 0)
                {
                    EncodeFailures++;
                    if (Time.unscaledTime > _nextLogTime)
                    {
                        _nextLogTime = Time.unscaledTime + 2f;
                        Debug.LogError("[stream] EncodeArrayToJPG returned empty");
                    }
                    return;
                }

                LastJpegBytes = jpeg.Length;
                int chunks = _sender.SendFrame(jpeg, w, h, StreamConfig.Quality, StreamConfig.Fps);
                if (chunks > 0)
                {
                    FramesEncoded++;
                    _measuredFrames++;
                }
                else
                {
                    EncodeFailures++;
                }
            }
            catch (Exception e)
            {
                EncodeFailures++;
                Status = "encode: " + e.Message;
                Debug.LogError("[stream] encode: " + e);
            }

            if (Time.unscaledTime > _measureWindowEnd)
            {
                _measuredFps = _measuredFrames / 2f;
                _measuredFrames = 0;
                _measureWindowEnd = Time.unscaledTime + 2f;
            }

            Status = $"streaming {w}x{h} @{_measuredFps:F1}fps -> {StreamConfig.Host}:{StreamConfig.Port}";
            if (Time.unscaledTime > _nextLogTime)
            {
                _nextLogTime = Time.unscaledTime + 2f;
                Debug.Log($"[stream] {Status} frames={FramesEncoded} fail={EncodeFailures} " +
                          $"last={LastJpegBytes}B conn={_sender.Connected} err={_sender.LastError}");
            }
        }

        /// <summary>
        /// Kept for the array path; the texture path lets Unity handle the row order.
        /// </summary>
        void FlipRows(Color32[] pixels, int w, int h)
        {
            if (_rowTemp == null || _rowTemp.Length != w) _rowTemp = new Color32[w];
            for (int y = 0; y < h / 2; y++)
            {
                int top = y * w;
                int bottom = (h - 1 - y) * w;
                Array.Copy(pixels, top, _rowTemp, 0, w);
                Array.Copy(pixels, bottom, pixels, top, w);
                Array.Copy(_rowTemp, 0, pixels, bottom, w);
            }
        }

        void OnDestroy()
        {
            Debug.Log("[stream] OnDestroy");
            _sender?.Dispose();
            _sender = null;
        }

        void OnGUI()
        {
            var style = new GUIStyle(GUI.skin.label) { fontSize = 26, richText = false };
            string text =
                $"{Status}\n" +
                $"frames {FramesEncoded}  fail {EncodeFailures}  last {LastJpegBytes} B\n" +
                $"cfg {StreamConfig.Width}x{StreamConfig.Height} q{StreamConfig.Quality} @{StreamConfig.Fps}fps\n" +
                $"cam {Camera?.CurrentResolution} playing={(Camera != null && Camera.IsPlaying)}";
            GUI.color = Color.black;
            GUI.Label(new Rect(18, 14, 1400, 140), text, style);
            GUI.color = Color.white;
            GUI.Label(new Rect(16, 12, 1400, 140), text, style);
        }
    }
}
