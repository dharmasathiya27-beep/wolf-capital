"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";

export function useApi<T>(path: string) {
  const [state, setState] = useState<{
    data: T | null;
    error: string | null;
    key: string;
  }>({ data: null, error: null, key: "" });
  const [revision, setRevision] = useState(0);
  const key = `${path}:${revision}`;
  const reload = useCallback(() => setRevision((value) => value + 1), []);
  useEffect(() => {
    const controller = new AbortController();
    api<T>(path, { signal: controller.signal })
      .then((data) => {
        if (!controller.signal.aborted) setState({ data, error: null, key });
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted)
          setState({
            data: null,
            error:
              error instanceof Error ? error.message : "Unable to load data.",
            key,
          });
      });
    return () => controller.abort();
  }, [path, revision, key]);
  return {
    data: state.key === key ? state.data : null,
    error: state.key === key ? state.error : null,
    loading: state.key !== key,
    reload,
  };
}
