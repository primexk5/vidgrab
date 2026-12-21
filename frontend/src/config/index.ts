/**
 * App configuration. Set EXPO_PUBLIC_API_URL in .env or in eas.json before building.
 * 10.0.2.2 is the Android emulator's alias for the host machine's localhost.
 */
export const API_BASE_URL = (process.env.EXPO_PUBLIC_API_URL ?? 'http://10.0.2.2:8000').replace(/\/+$/, '');

export const APP_NAME = 'VidGrab';
export const JOB_POLL_INTERVAL_MS = 1000;
export const JOB_POLL_MAX_NETWORK_FAILURES = 4;

export const HISTORY_STORAGE_KEY = 'vidgrab.history.v1';
export const THEME_STORAGE_KEY = 'vidgrab.theme.v1';

export const DOWNLOAD_DIR_NAME = 'vidgrab';
export const MAX_HISTORY_ENTRIES = 200;

export type ThemePreference = 'system' | 'light' | 'dark';
