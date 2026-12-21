const { withDangerousMod } = require('@expo/config-plugins');
const fs = require('fs');
const path = require('path');

const PROGUARD_RULES = `
# AndroidX WorkManager/Room instantiate these classes reflectively. Without
# these keep rules R8 renames WorkDatabase and the release app crashes in
# InitializationProvider before React Native starts.
-keep class androidx.work.** { *; }
-keep class * extends androidx.room.RoomDatabase { *; }
-dontwarn androidx.work.**
`;

module.exports = function withProguardRules(config) {
  return withDangerousMod(config, [
    'android',
    (config) => {
      const proguardPath = path.join(
        config.modRequest.platformProjectRoot,
        'app',
        'proguard-rules.pro',
      );
      fs.mkdirSync(path.dirname(proguardPath), { recursive: true });
      const existing = fs.existsSync(proguardPath)
        ? fs.readFileSync(proguardPath, 'utf8')
        : '';

      if (!existing.includes('androidx.work.**')) {
        fs.writeFileSync(proguardPath, `${existing.trimEnd()}\n${PROGUARD_RULES}`);
      }
      return config;
    },
  ]);
};
