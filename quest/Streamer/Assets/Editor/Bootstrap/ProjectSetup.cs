using System;
using System.IO;
using System.Linq;
using Meta.XR;
using UnityEditor;
using UnityEditor.Build;
using UnityEditor.Build.Reporting;
using UnityEditor.SceneManagement;
using UnityEditor.XR.Management;
using UnityEditor.XR.Management.Metadata;
using UnityEditor.XR.OpenXR.Features;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.XR.Management;

namespace Bench.Editor
{
    /// <summary>
    /// One-shot project configuration + Android build. Run headless:
    ///   Unity.exe -batchmode -quit -projectPath . -executeMethod Bench.Editor.ProjectSetup.ConfigureAndBuild
    /// </summary>
    public static class ProjectSetup
    {
        const string BundleId = "com.ieee.bench.passthroughstream";
        const string ScenePath = "Assets/Scenes/Streamer.unity";
        const string ApkPath = "Build/passthrough-stream.apk";
        const string RigPrefab = "Packages/com.meta.xr.sdk.core/Prefabs/OVRCameraRig.prefab";
        const string MetaFeatureSetId = "com.meta.openxr.featureset.metaxr";

        [MenuItem("Bench/Configure project")]
        public static void Configure() => ConfigureInternal(saveScene: true);

        [MenuItem("Bench/Build APK")]
        public static void ConfigureAndBuild()
        {
            ConfigureInternal(saveScene: true);
            Build();
        }

        static void ConfigureInternal(bool saveScene)
        {
            ApplyPlayerSettings();
            EnableOpenXR();
            ApplyMetaProjectConfig();
            if (saveScene) BuildScene();
            AssetDatabase.SaveAssets();
        }

        static void ApplyPlayerSettings()
        {
            PlayerSettings.SetApplicationIdentifier(NamedBuildTarget.Android, BundleId);
            PlayerSettings.bundleVersion = "1.0.0";
            PlayerSettings.SetScriptingBackend(NamedBuildTarget.Android, ScriptingImplementation.IL2CPP);
            PlayerSettings.Android.targetArchitectures = AndroidArchitecture.ARM64;
            PlayerSettings.Android.minSdkVersion = AndroidSdkVersions.AndroidApiLevel32;
            PlayerSettings.Android.targetSdkVersion = AndroidSdkVersions.AndroidApiLevel34;
            PlayerSettings.Android.forceInternetPermission = true;
            PlayerSettings.colorSpace = ColorSpace.Linear;
            PlayerSettings.SetUseDefaultGraphicsAPIs(BuildTarget.Android, false);
            PlayerSettings.SetGraphicsAPIs(BuildTarget.Android,
                new[] { GraphicsDeviceType.Vulkan, GraphicsDeviceType.OpenGLES3 });
            PlayerSettings.MTRendering = true;
            PlayerSettings.SetApiCompatibilityLevel(NamedBuildTarget.Android, ApiCompatibilityLevel.NET_Standard);
            PlayerSettings.productName = "Bench Passthrough Stream";
            PlayerSettings.companyName = "IEEE bench";
            PlayerSettings.defaultInterfaceOrientation = UIOrientation.LandscapeLeft;
            PlayerSettings.Android.androidTVCompatibility = false;
        }

        static void EnableOpenXR()
        {
            var buildTargetGroup = BuildTargetGroup.Android;
            XRGeneralSettingsPerBuildTarget container = null;
            if (!EditorBuildSettings.TryGetConfigObject(XRGeneralSettings.settingsKey, out container) || container == null)
            {
                var getOrCreate = typeof(XRGeneralSettingsPerBuildTarget).GetMethod(
                    "GetOrCreate", System.Reflection.BindingFlags.Static | System.Reflection.BindingFlags.NonPublic);
                getOrCreate?.Invoke(null, null);
                EditorBuildSettings.TryGetConfigObject(XRGeneralSettings.settingsKey, out container);
            }
            if (container == null) throw new Exception("no XR settings container");

            if (!container.HasSettingsForBuildTarget(buildTargetGroup))
                container.CreateDefaultSettingsForBuildTarget(buildTargetGroup);
            if (!container.HasManagerSettingsForBuildTarget(buildTargetGroup))
                container.CreateDefaultManagerSettingsForBuildTarget(buildTargetGroup);
            AssetDatabase.SaveAssets();

            var settings = XRGeneralSettingsPerBuildTarget.XRGeneralSettingsForBuildTarget(buildTargetGroup);
            if (settings == null)
                throw new Exception("no XR general settings for Android");

            settings.InitManagerOnStart = true;
            var manager = settings.Manager;
            if (manager == null) throw new Exception("no XR manager");

            if (!manager.loaders.OfType<UnityEngine.XR.OpenXR.OpenXRLoader>().Any())
            {
                bool ok = XRPackageMetadataStore.AssignLoader(
                    manager, "UnityEngine.XR.OpenXR.OpenXRLoader", buildTargetGroup);
                if (!ok) throw new Exception("could not assign OpenXR loader");
            }

            EditorUtility.SetDirty(settings);
            EditorUtility.SetDirty(manager);

            // Meta XR feature set: Quest Support in both directions, on Android.
            var set = OpenXRFeatureSetManager.GetFeatureSetWithId(buildTargetGroup, MetaFeatureSetId);
            if (set == null) throw new Exception("Meta XR feature set not found");
            if (!set.isEnabled)
            {
                set.isEnabled = true;
                OpenXRFeatureSetManager.SetFeaturesFromEnabledFeatureSets(buildTargetGroup);
            }

            Debug.Log("OpenXR enabled for Android with the Meta XR feature set");
        }

        static void ApplyMetaProjectConfig()
        {
            var config = OVRProjectConfig.CachedProjectConfig;
            config.insightPassthroughSupport = OVRProjectConfig.FeatureSupport.Supported;
            config.isPassthroughCameraAccessEnabled = true;
            config.handTrackingSupport = OVRProjectConfig.HandTrackingSupport.ControllersAndHands;
            OVRProjectConfig.CommitProjectConfig(config);
            Debug.Log("OVRProjectConfig: passthrough supported, camera access enabled");
        }

        static void BuildScene()
        {
            var dir = Path.GetDirectoryName(ScenePath);
            if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);

            var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);

            var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(RigPrefab);
            if (prefab == null) throw new Exception("missing " + RigPrefab);
            var rig = (GameObject)PrefabUtility.InstantiatePrefab(prefab);
            rig.name = "OVRCameraRig";

            var manager = rig.GetComponentInChildren<OVRManager>(true);
            if (manager != null)
            {
                manager.isInsightPassthroughEnabled = true;
                // internal bool: set through serialization
                var so = new SerializedObject(manager);
                var request = so.FindProperty("requestPassthroughCameraAccessPermissionOnStartup");
                if (request != null) request.boolValue = true;
                so.ApplyModifiedPropertiesWithoutUndo();
            }

            var eye = rig.transform.Find("TrackingSpace/CenterEyeAnchor");
            if (eye != null)
            {
                var layer = eye.gameObject.AddComponent<OVRPassthroughLayer>();
                layer.overlayType = OVROverlay.OverlayType.Underlay;
            }
            else
            {
                Debug.LogWarning("CenterEyeAnchor not found; passthrough background not composited");
            }

            var streamerGo = new GameObject("PassthroughStreamer");
            var camera = streamerGo.AddComponent<PassthroughCameraAccess>();
            camera.CameraPosition = PassthroughCameraAccess.CameraPositionType.Left;
            camera.MaxFramerate = 10;
            var streamer = streamerGo.AddComponent<Bench.Stream.PassthroughStreamer>();
            streamer.Camera = camera;

            EditorSceneManager.SaveScene(scene, ScenePath);
            EditorBuildSettings.scenes = new[] { new EditorBuildSettingsScene(ScenePath, true) };
            Debug.Log("scene written: " + ScenePath);
        }

        static void Build()
        {
            Directory.CreateDirectory("Build");
            var options = new BuildPlayerOptions
            {
                scenes = new[] { ScenePath },
                locationPathName = ApkPath,
                target = BuildTarget.Android,
                targetGroup = BuildTargetGroup.Android,
                options = BuildOptions.None,
            };

            var report = BuildPipeline.BuildPlayer(options);
            Debug.Log($"build result {report.summary.result} " +
                      $"{report.summary.totalSize / 1024} KiB -> {ApkPath}");
            if (report.summary.result != BuildResult.Succeeded)
                throw new Exception("build failed: " + report.summary.result);
        }
    }
}
