import Constants from 'expo-constants';
import { Directory, File, Paths } from 'expo-file-system';
import * as IntentLauncher from 'expo-intent-launcher';
import * as MediaLibrary from 'expo-media-library';
import * as Sharing from 'expo-sharing';
import { Linking, Platform } from 'react-native';

import { DOWNLOAD_DIR_NAME } from '@/config';
import type { FormatKind } from '@/types/media';

export interface SaveToGalleryResult {
  savedToGallery: boolean;
  assetId: string | null;
  permissionDenied: boolean;
}

export function mimeTypeForKind(kind: FormatKind): string {
  return kind === 'video' ? 'video/mp4' : 'audio/mpeg';
}

/** Directory inside the app's document storage that holds one downloaded file. */
export function getJobDirectory(jobId: string): Directory {
  const directory = new Directory(Paths.document, DOWNLOAD_DIR_NAME, jobId);
  if (!directory.exists) {
    directory.create({ intermediates: true, idempotent: true });
  }
  return directory;
}

export function fileExists(uri: string): boolean {
  try {
    return new File(uri).exists;
  } catch {
    return false;
  }
}

/**
 * Saves a local file to the device media library (gallery for videos, music
 * library for audio). Uses write-only permissions, which is what Android 10+
 * needs for media created by the app and avoids requesting full library access.
 */
export async function saveToGallery(fileUri: string, kind: FormatKind): Promise<SaveToGalleryResult> {
  const granular: MediaLibrary.GranularPermission[] = [kind === 'video' ? 'video' : 'audio'];
  try {
    let permission = await MediaLibrary.getPermissionsAsync(true, granular);
    if (!permission.granted && permission.canAskAgain) {
      permission = await MediaLibrary.requestPermissionsAsync(true, granular);
    }
    if (!permission.granted) {
      return { savedToGallery: false, assetId: null, permissionDenied: !permission.canAskAgain };
    }

    const asset = await MediaLibrary.Asset.create(fileUri);
    return { savedToGallery: true, assetId: asset.id, permissionDenied: false };
  } catch (error) {
    console.warn('saveToGallery failed', error);
    return { savedToGallery: false, assetId: null, permissionDenied: true };
  }
}

/** Removes the copy from the gallery; failures (e.g. already deleted) are ignored. */
export async function removeGalleryAsset(assetId: string | null | undefined): Promise<void> {
  if (!assetId) return;
  try {
    await new MediaLibrary.Asset(assetId).delete();
  } catch (error) {
    console.warn('removeGalleryAsset failed', error);
  }
}

/** Deletes the app-local copy of a download and its now-empty job directory. */
export function deleteLocalFile(uri: string | null | undefined): void {
  if (!uri) return;
  try {
    const file = new File(uri);
    const parent = file.parentDirectory;
    if (file.exists) file.delete();
    if (parent && parent.name !== DOWNLOAD_DIR_NAME && parent.exists && parent.list().length === 0) {
      parent.delete();
    }
  } catch (error) {
    console.warn('deleteLocalFile failed', error);
  }
}

export async function shareLocalFile(uri: string, kind: FormatKind, title: string): Promise<void> {
  if (!fileExists(uri)) {
    throw new Error('This file is no longer on your device. Please download it again.');
  }
  const available = await Sharing.isAvailableAsync();
  if (!available) {
    throw new Error('Sharing is not available on this device.');
  }
  await Sharing.shareAsync(uri, {
    mimeType: mimeTypeForKind(kind),
    dialogTitle: `Share ${title}`,
    UTI: kind === 'video' ? 'public.movie' : 'public.mp3',
  });
}

/** Opens this app's system settings page (used when a permission is permanently denied). */
export async function openAppSettings(): Promise<void> {
  if (Platform.OS === 'android') {
    const packageName = Constants.expoConfig?.android?.package ?? 'com.vidgrab.app';
    await IntentLauncher.startActivityAsync(IntentLauncher.ActivityAction.APPLICATION_DETAILS_SETTINGS, {
      data: `package:${packageName}`,
    });
    return;
  }
  await Linking.openSettings();
}
