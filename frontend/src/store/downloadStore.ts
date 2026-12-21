import { isAxiosError } from 'axios';
import { File, type DownloadTask } from 'expo-file-system';
import { create } from 'zustand';

import { JOB_POLL_INTERVAL_MS, JOB_POLL_MAX_NETWORK_FAILURES } from '@/config';
import { cancelDownloadJob, createDownloadJob, fetchJobStatus, getDownloadFileUrl } from '@/lib/api';
import { deleteLocalFile, getJobDirectory, saveToGallery } from '@/lib/device';
import { normalizeApiError } from '@/lib/errors';
import type {
  ActiveDownload,
  DownloadStatus,
  HistoryEntry,
  StartDownloadInput,
} from '@/types/download';
import type { ApiErrorPayload, ServerJobStatus } from '@/types/media';

import { useHistoryStore } from './historyStore';

type SetState = (partial: Partial<DownloadState> | ((state: DownloadState) => Partial<DownloadState>)) => void;

interface RunRuntime {
  runId: number;
  /** Matches ActiveDownload.id for the whole lifetime of this download. */
  activeId: string;
  jobId: string | null;
  cancelled: boolean;
  paused: boolean;
  wakeResolvers: (() => void)[];
  task: DownloadTask | null;
  partialFile: File | null;
  lastProgressWrite: number;
}

interface DownloadState {
  active: ActiveDownload | null;
  /** Creates the server job and starts the background pipeline. Returns false when another download is running. */
  startDownload: (input: StartDownloadInput) => Promise<boolean>;
  pause: () => Promise<void>;
  resume: () => Promise<void>;
  cancel: () => Promise<void>;
  retry: () => Promise<boolean>;
  dismiss: () => void;
  retrySaveToGallery: () => Promise<boolean>;
}

const TERMINAL_OR_BUSY: DownloadStatus[] = ['queued', 'preparing', 'transferring', 'paused', 'saving'];

let currentRuntime: RunRuntime | null = null;
let runCounter = 0;

export function isDownloadBusy(active: ActiveDownload | null): boolean {
  return !!active && TERMINAL_OR_BUSY.includes(active.status);
}

function wake(runtime: RunRuntime): void {
  const resolvers = runtime.wakeResolvers;
  runtime.wakeResolvers = [];
  resolvers.forEach((resolve) => resolve());
}

function waitForWake(runtime: RunRuntime): Promise<void> {
  return new Promise((resolve) => {
    runtime.wakeResolvers.push(resolve);
  });
}

function delay(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function isStale(runtime: RunRuntime): boolean {
  return runtime.cancelled || currentRuntime !== runtime;
}

function updateActive(
  set: SetState,
  runtime: RunRuntime,
  patch: Partial<ActiveDownload>,
  options: { force?: boolean; minIntervalMs?: number } = {},
): void {
  if (!options.force && currentRuntime !== runtime) return;

  const now = Date.now();
  if (!options.force && options.minIntervalMs && now - runtime.lastProgressWrite < options.minIntervalMs) {
    return;
  }
  if (options.minIntervalMs) {
    runtime.lastProgressWrite = now;
  }

  set((state) => {
    if (!state.active || state.active.id !== runtime.activeId) return state;
    return { active: { ...state.active, ...patch } };
  });
}

function errorForJobState(status: ServerJobStatus): ApiErrorPayload {
  if (status.error?.message) return status.error;
  if (status.status === 'cancelled') {
    return { code: 'job_cancelled', message: 'This download was cancelled.' };
  }
  if (status.status === 'expired') {
    return { code: 'file_expired', message: 'This file expired on the server. Please download it again.' };
  }
  return { code: 'download_failed', message: 'The server could not prepare this download. Please try again.' };
}

function sanitizeFileName(serverName: string | null | undefined, title: string, fallbackExt: string): string {
  const raw = (serverName && serverName.trim()) || `${title || 'vidgrab'}.${fallbackExt}`;
  const cleaned = raw
    .replace(/[\\/:*?"<>|\x00-\x1f]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .replace(/^\.+/, '');
  const safe = cleaned || `vidgrab-${Date.now()}.${fallbackExt}`;
  if (safe.length <= 100) return safe;

  const hasExt = safe.toLowerCase().endsWith(`.${fallbackExt.toLowerCase()}`);
  const base = hasExt ? safe.slice(0, -(fallbackExt.length + 1)) : safe;
  return `${base.slice(0, 88).trim() || 'vidgrab'}.${fallbackExt}`;
}

function describeTransferFailure(error: unknown): string {
  const message = error instanceof Error ? error.message : String(error);
  if (/404|not found|expired/i.test(message)) {
    return 'The file expired on the server before the transfer finished. Please download it again.';
  }
  if (/network|connect|timeout|unable to resolve|host|socket/i.test(message)) {
    return 'The connection was interrupted while downloading to your device. Tap Retry to continue.';
  }
  return 'The file could not be downloaded to your device. Please check your storage and try again.';
}

/**
 * Polls the backend until the server-side job completes, then transfers the
 * finished file with a native DownloadTask (supports pause, resume and cancel).
 */
async function waitForServerJob(runtime: RunRuntime, jobId: string, set: SetState): Promise<ServerJobStatus | null> {
  let networkFailures = 0;

  while (!isStale(runtime)) {
    while (runtime.paused && !isStale(runtime)) {
      await waitForWake(runtime);
    }
    if (isStale(runtime)) return null;

    let status: ServerJobStatus;
    try {
      status = await fetchJobStatus(jobId);
      networkFailures = 0;
    } catch (error) {
      if (isStale(runtime)) return null;
      // 4xx responses (expired job, rate limit, ...) will not fix themselves: fail fast.
      if (isAxiosError(error) && error.response && error.response.status < 500) {
        throw normalizeApiError(error);
      }
      networkFailures += 1;
      if (networkFailures >= JOB_POLL_MAX_NETWORK_FAILURES) {
        throw normalizeApiError(error);
      }
      await delay(JOB_POLL_INTERVAL_MS * 1.5);
      continue;
    }

    if (isStale(runtime)) return null;

    if (status.status === 'completed') {
      updateActive(set, runtime, {
        serverProgress: 100,
        progress: 50,
        stage: 'Preparing device transfer…',
      });
      return status;
    }

    if (status.status === 'failed' || status.status === 'cancelled' || status.status === 'expired') {
      throw errorForJobState(status);
    }

    if (!runtime.paused) {
      const serverProgress = Math.max(0, Math.min(100, status.progress));
      updateActive(set, runtime, {
        serverProgress,
        progress: Math.max(1, Math.min(50, serverProgress * 0.5)),
        status: 'preparing',
        stage: status.stage || 'Preparing download on the server…',
      });
    }

    await delay(JOB_POLL_INTERVAL_MS);
  }

  return null;
}

async function runPipeline(runtime: RunRuntime, input: StartDownloadInput): Promise<void> {
  const jobId = runtime.jobId;
  if (!jobId) return;

  const set: SetState = (partial) => useDownloadStore.setState(partial);
  let completed = false;

  try {
    const serverJob = await waitForServerJob(runtime, jobId, set);
    if (!serverJob || isStale(runtime)) return;

    const fileName = sanitizeFileName(serverJob.filename, input.title, input.format.ext);
    const knownSize = serverJob.filesize ?? null;

    updateActive(set, runtime, {
      phase: 'transferring',
      status: 'transferring',
      progress: 50,
      serverProgress: 100,
      fileName,
      filesize: knownSize,
      stage: 'Starting device transfer…',
      error: null,
    });

    const directory = getJobDirectory(jobId);
    const destination = new File(directory, fileName);
    if (destination.exists) destination.delete();
    runtime.partialFile = destination;

    const task = File.createDownloadTask(getDownloadFileUrl(jobId), destination, {
      // Continues while the app is backgrounded on iOS. Android keeps the task in
      // the app process; the server keeps the finished file for one hour for retries.
      sessionType: 'background',
      onProgress: ({ bytesWritten, totalBytes }) => {
        if (isStale(runtime) || runtime.paused) return;
        const total = totalBytes > 0 ? totalBytes : knownSize ?? 0;
        const ratio = total > 0 ? Math.max(0, Math.min(1, bytesWritten / total)) : 0;
        updateActive(
          set,
          runtime,
          {
            transferProgress: Math.round(ratio * 100),
            progress: 50 + ratio * 44,
            transferredBytes: bytesWritten,
            filesize: total > 0 ? total : knownSize,
            stage: 'Downloading to your device…',
          },
          { minIntervalMs: 100 },
        );
      },
    });
    runtime.task = task;

    let result: File | null;
    try {
      result = await task.downloadAsync();
      while (result === null) {
        if (isStale(runtime)) return;
        await waitForWake(runtime);
        if (isStale(runtime)) return;
        updateActive(set, runtime, { status: 'transferring', stage: 'Resuming device transfer…' });
        result = await task.resumeAsync();
      }
    } catch (error) {
      if (isStale(runtime)) return;
      const failure = new Error(describeTransferFailure(error)) as Error & { code?: string };
      failure.code = 'transfer_failed';
      throw failure;
    }

    runtime.task = null;
    if (isStale(runtime)) return;

    const finalFile = result;
    const finalSize = finalFile.exists && finalFile.size > 0 ? finalFile.size : knownSize ?? 0;

    updateActive(set, runtime, {
      phase: 'saving',
      status: 'saving',
      progress: 96,
      transferProgress: 100,
      stage: 'Saving to your gallery…',
      fileUri: finalFile.uri,
      fileName: finalFile.name,
      filesize: finalSize,
    });

    const gallery = await saveToGallery(finalFile.uri, input.format.kind);
    if (isStale(runtime)) return;

    const savedAt = Date.now();
    const entry: HistoryEntry = {
      id: jobId,
      url: input.url,
      platform: input.platform,
      title: input.title,
      thumbnail: input.thumbnail,
      duration: input.duration,
      formatId: input.format.formatId,
      kind: input.format.kind,
      quality: input.format.quality,
      ext: input.format.ext,
      fileUri: finalFile.uri,
      fileName: finalFile.name,
      filesize: finalSize,
      savedAt,
      assetId: gallery.assetId,
      savedToGallery: gallery.savedToGallery,
    };
    useHistoryStore.getState().addEntry(entry);

    completed = true;
    updateActive(set, runtime, {
      status: 'completed',
      progress: 100,
      stage: gallery.savedToGallery ? 'Saved to your gallery' : 'Saved inside VidGrab',
      fileUri: finalFile.uri,
      fileName: finalFile.name,
      filesize: finalSize,
      savedAt,
      savedToGallery: gallery.savedToGallery,
      assetId: gallery.assetId,
      error: gallery.permissionDenied
        ? {
            code: 'gallery_permission',
            message:
              'Gallery access was denied, so the file is kept inside the app. Allow storage access in Settings to add it to your gallery.',
          }
        : null,
    });
  } catch (error) {
    if (isStale(runtime)) return;
    const apiError = normalizeApiError(error);
    updateActive(set, runtime, {
      status: 'failed',
      stage: 'Download failed',
      error: apiError,
    });
  } finally {
    if (!completed && runtime.partialFile) {
      deleteLocalFile(runtime.partialFile.uri);
    }
  }
}

export const useDownloadStore = create<DownloadState>()((set, get) => ({
  active: null,

  startDownload: async (input) => {
    const existing = get().active;
    if (existing && TERMINAL_OR_BUSY.includes(existing.status)) {
      return false;
    }

    runCounter += 1;
    const runtime: RunRuntime = {
      runId: runCounter,
      activeId: `local-${runCounter}-${Date.now()}`,
      jobId: null,
      cancelled: false,
      paused: false,
      wakeResolvers: [],
      task: null,
      partialFile: null,
      lastProgressWrite: 0,
    };
    currentRuntime = runtime;

    const active: ActiveDownload = {
      id: runtime.activeId,
      jobId: null,
      url: input.url,
      platform: input.platform,
      title: input.title,
      thumbnail: input.thumbnail,
      duration: input.duration,
      format: input.format,
      status: 'queued',
      phase: 'preparing',
      progress: 1,
      serverProgress: 0,
      transferProgress: 0,
      transferredBytes: null,
      stage: 'Creating download job…',
      error: null,
      fileUri: null,
      fileName: null,
      filesize: null,
      savedToGallery: false,
      assetId: null,
      savedAt: null,
      createdAt: Date.now(),
    };
    set({ active });

    let created;
    try {
      created = await createDownloadJob(input.url, input.format.formatId);
    } catch (error) {
      if (currentRuntime === runtime) {
        updateActive(set, runtime, {
          status: 'failed',
          stage: 'Could not start the download',
          error: normalizeApiError(error),
        });
        currentRuntime = null;
      }
      return true;
    }

    if (currentRuntime !== runtime || runtime.cancelled) {
      // Cancelled while POST /download was in flight: release the server job.
      void cancelDownloadJob(created.job_id).catch(() => undefined);
      return true;
    }

    runtime.jobId = created.job_id;
    if (runtime.paused) {
      // The user paused while the job was being created; keep the paused state.
      updateActive(set, runtime, { jobId: created.job_id });
    } else {
      updateActive(set, runtime, {
        jobId: created.job_id,
        status: 'preparing',
        stage: 'Queued on the server…',
      });
    }

    void runPipeline(runtime, input);
    return true;
  },

  pause: async () => {
    const active = get().active;
    const runtime = currentRuntime;
    if (!active || !runtime || active.id !== runtime.activeId) return;

    if (active.phase === 'preparing' && (active.status === 'preparing' || active.status === 'queued')) {
      runtime.paused = true;
      updateActive(set, runtime, { status: 'paused', stage: 'Paused' });
      return;
    }

    if (active.phase === 'transferring' && active.status === 'transferring') {
      runtime.paused = true;
      try {
        await runtime.task?.pauseAsync();
      } catch (error) {
        // The transfer may have completed between the tap and the native call.
        console.warn('pauseAsync failed', error);
        if (currentRuntime === runtime) runtime.paused = false;
        return;
      }
      if (currentRuntime !== runtime) return;
      const current = get().active;
      if (!current || current.id !== runtime.activeId || current.phase !== 'transferring') return;
      if (current.status !== 'transferring') {
        runtime.paused = false;
        return;
      }
      updateActive(set, runtime, { status: 'paused', stage: 'Paused' });
    }
  },

  resume: async () => {
    const active = get().active;
    const runtime = currentRuntime;
    if (!active || !runtime || active.id !== runtime.activeId || active.status !== 'paused') return;

    runtime.paused = false;
    if (active.phase === 'preparing') {
      updateActive(set, runtime, { status: 'preparing', stage: 'Resuming…' });
      wake(runtime);
      return;
    }
    if (active.phase === 'transferring') {
      updateActive(set, runtime, { status: 'transferring', stage: 'Resuming device transfer…' });
      wake(runtime);
    }
  },

  cancel: async () => {
    const active = get().active;
    if (!active || !TERMINAL_OR_BUSY.includes(active.status) || active.phase === 'saving') return;

    const runtime = currentRuntime;
    if (runtime && runtime.activeId === active.id) {
      runtime.cancelled = true;
      runtime.paused = false;
      const task = runtime.task;
      runtime.task = null;
      currentRuntime = null;
      wake(runtime);
      try {
        task?.cancel();
      } catch (error) {
        console.warn('cancel task failed', error);
      }
      if (runtime.jobId) {
        void cancelDownloadJob(runtime.jobId).catch(() => undefined);
      }
      if (runtime.partialFile) {
        // The pipeline's finally block also cleans up once the native task settles.
        deleteLocalFile(runtime.partialFile.uri);
      }
    }

    set((state) =>
      state.active && state.active.id === active.id
        ? { active: { ...state.active, status: 'cancelled', stage: 'Cancelled', error: null } }
        : state,
    );
  },

  retry: async () => {
    const active = get().active;
    if (!active || TERMINAL_OR_BUSY.includes(active.status)) return false;

    currentRuntime = null;
    const input: StartDownloadInput = {
      url: active.url,
      platform: active.platform,
      title: active.title,
      thumbnail: active.thumbnail,
      duration: active.duration,
      format: active.format,
    };
    set({ active: null });
    return get().startDownload(input);
  },

  dismiss: () => {
    const active = get().active;
    if (active && TERMINAL_OR_BUSY.includes(active.status)) return;
    currentRuntime = null;
    set({ active: null });
  },

  retrySaveToGallery: async () => {
    const active = get().active;
    if (!active || active.status !== 'completed' || !active.fileUri) return false;

    const result = await saveToGallery(active.fileUri, active.format.kind);
    if (result.savedToGallery) {
      set((state) =>
        state.active && state.active.id === active.id
          ? {
              active: {
                ...state.active,
                savedToGallery: true,
                assetId: result.assetId,
                stage: 'Saved to your gallery',
                error: null,
              },
            }
          : state,
      );
      if (active.jobId) {
        useHistoryStore.getState().markSavedToGallery(active.jobId, result.assetId);
      }
      return true;
    }

    set((state) =>
      state.active && state.active.id === active.id
        ? {
            active: {
              ...state.active,
              error: {
                code: 'gallery_permission',
                message: 'Gallery access is still blocked. Enable photos/media permission for VidGrab in Settings.',
              },
            },
          }
        : state,
    );
    return false;
  },
}));
