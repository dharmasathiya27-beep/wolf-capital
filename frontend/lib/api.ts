export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`/api/${path}`, {
    ...options,
    headers: { "Content-Type": "application/json", ...options?.headers },
    cache: "no-store",
  });
  if (!response.ok) {
    if (response.status === 401 && !path.startsWith("auth/") && typeof window !== "undefined") window.location.assign("/login");
    let message = `Request failed (${response.status}).`;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") message = body.detail;
      else if (Array.isArray(body.detail)) {
        const validationMessages = body.detail
          .filter(
            (issue: unknown): issue is { msg: string } =>
              typeof issue === "object" &&
              issue !== null &&
              "msg" in issue &&
              typeof issue.msg === "string",
          )
          .map((issue: { msg: string }) => issue.msg);
        if (validationMessages.length) message = validationMessages.join(" ");
      }
    } catch {
      /* Preserve a safe error for non-JSON upstream responses. */
    }
    throw new Error(message);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}
