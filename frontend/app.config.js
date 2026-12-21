/**
 * Dynamic Expo config. Credentials stay out of app.json and are injected through
 * environment variables (EXPO_PUBLIC_EAS_PROJECT_ID, GOOGLE_MAPS_API_KEY, ...).
 */
module.exports = ({ config }) => {
  const projectId = process.env.EXPO_PUBLIC_EAS_PROJECT_ID ?? config.extra?.eas?.projectId;

  return {
    ...config,
    extra: {
      ...(config.extra ?? {}),
      ...(projectId ? { eas: { ...(config.extra?.eas ?? {}), projectId } } : {}),
    },
    plugins: [
      ...(config.plugins ?? []),
      [
        // Android share sheet: receive links shared from YouTube, Facebook, TikTok, Chrome, etc.
        'expo-sharing',
        {
          android: {
            enabled: true,
            singleShareMimeTypes: ['text/plain'],
            multipleShareMimeTypes: ['text/plain'],
          },
          ios: { enabled: false },
        },
      ],
      [
        'expo-media-library',
        {
          photosPermission: 'Allow VidGrab to access your photos and videos.',
          savePhotosPermission: 'Allow VidGrab to save downloaded videos and audio to your gallery.',
          granularPermissions: ['video', 'audio'],
        },
      ],
      ['expo-video', { supportsPictureInPicture: false }],
      ['expo-audio', { enableBackgroundPlayback: false, recordAudioAndroid: false }],
      require('./plugins/withProguardRules'),
    ],
  };
};
