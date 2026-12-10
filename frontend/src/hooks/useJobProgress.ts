import { useEffect, useState } from 'react';
import { apiClient } from '../services/apiClient';
import type { ProcessingJobOut } from '../types/api';

/**
 * Acompanha o progresso real de uma tarefa no servidor usando Server-Sent Events (SSE)
 * com fallback automático para polling REST, sem qualquer barra de progresso fictícia.
 */
export function useJobProgress(jobId: string | undefined) {
  const [job, setJob] = useState<ProcessingJobOut | null>(null);
  const [loading, setLoading] = useState<boolean>(Boolean(jobId));
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!jobId) return;
    let isCancelled = false;
    let pollTimer: number | undefined;
    let eventSource: EventSource | null = null;

    const fetchOnce = async () => {
      try {
        const data = await apiClient.getJob(jobId);
        if (!isCancelled) {
          setJob(data);
          setLoading(false);
          setError(null);
        }
        return data;
      } catch (err) {
        if (!isCancelled) {
          setError(err instanceof Error ? err.message : 'Falha ao consultar tarefa');
          setLoading(false);
        }
        return null;
      }
    };

    const startPollingFallback = () => {
      pollTimer = window.setInterval(async () => {
        const latest = await fetchOnce();
        if (latest && (latest.state === 'READY' || latest.state === 'FAILED')) {
          window.clearInterval(pollTimer);
        }
      }, 2500);
    };

    fetchOnce().then((initial) => {
      if (isCancelled || !initial) return;
      if (initial.state === 'READY' || initial.state === 'FAILED') return;

      if (typeof EventSource !== 'undefined') {
        eventSource = new EventSource(`${apiClient.apiBase}/jobs/${jobId}/stream`);
        eventSource.onmessage = (ev) => {
          try {
            const parsed = JSON.parse(ev.data) as ProcessingJobOut;
            if (!isCancelled) {
              setJob(parsed);
              setLoading(false);
            }
            if (parsed.state === 'READY' || parsed.state === 'FAILED') {
              eventSource?.close();
            }
          } catch {
            // ignora mensagem malformada
          }
        };
        eventSource.onerror = () => {
          eventSource?.close();
          if (!isCancelled && !pollTimer) {
            startPollingFallback();
          }
        };
      } else {
        startPollingFallback();
      }
    });

    return () => {
      isCancelled = true;
      eventSource?.close();
      if (pollTimer) window.clearInterval(pollTimer);
    };
  }, [jobId]);

  return { job, loading, error };
}
