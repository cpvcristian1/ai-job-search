import type { CapacitorConfig } from '@capacitor/cli';

const config: CapacitorConfig = {
  appId: 'com.autojob.app',
  appName: 'AutoJob',
  webDir: 'www',
  server: {
    androidScheme: 'https',
    iosScheme: 'capacitor',
    cleartext: true
  }
};

export default config;
