import { issueSignedToken } from "@vercel/blob";
import { handleUploadPresigned, type HandleUploadPresignedBody } from "@vercel/blob/client";

const MAXIMUM_FILE_SIZE = 100 * 1024 * 1024;
const ALLOWED_CONTENT_TYPES = ["application/octet-stream", "application/pdf", "image/*", "audio/*", "video/*"];

type UploadPayload = {
  project_id?: string;
  id?: string;
  filename?: string;
  size?: number;
  content_type?: string;
};

export async function POST(request: Request): Promise<Response> {
  const authorization = request.headers.get("authorization");
  const cookie = request.headers.get("cookie");
  const backend = process.env.BRIEFREADY_BACKEND_URL ?? process.env.NEXT_PUBLIC_API_URL;
  if ((!authorization && !cookie) || !backend) return Response.json({ error: "Upload authorization is unavailable." }, { status: 401 });

  try {
    const body = await request.json() as HandleUploadPresignedBody;
    const result = await handleUploadPresigned({
      body,
      request,
      webhookPublicKey: process.env.BLOB_WEBHOOK_PUBLIC_KEY,
      getSignedToken: async (pathname, clientPayload) => {
        let payload: UploadPayload;
        try { payload = JSON.parse(clientPayload ?? "{}"); }
        catch { throw new Error("Invalid upload request."); }
        if (!payload.project_id || !payload.id || !payload.filename || !payload.size
          || !/^[a-f0-9]{32}$/.test(payload.id)) throw new Error("Invalid upload request.");

        const response = await fetch(`${backend}/api/v1/projects/${encodeURIComponent(payload.project_id)}/uploads/blob-authorize`, {
          method: "POST",
          headers: {
            ...(authorization ? { Authorization: authorization } : {}),
            ...(cookie ? { Cookie: cookie } : {}),
            Origin: request.headers.get("origin") ?? "",
            "X-BriefReady-AI-Consent": request.headers.get("x-briefready-ai-consent") ?? "",
            "Content-Type": "application/json"
          },
          body: JSON.stringify({ id: payload.id, filename: payload.filename, size: payload.size, content_type: payload.content_type ?? "" }),
          cache: "no-store",
        });
        if (!response.ok) throw new Error("Project upload authorization failed.");
        const allowed = await response.json() as { pathname?: string; max_bytes?: number };
        if (pathname !== allowed.pathname || !allowed.max_bytes || payload.size > allowed.max_bytes) {
          throw new Error("Upload path or size is not authorized.");
        }
        const maximumSizeInBytes = Math.min(allowed.max_bytes, MAXIMUM_FILE_SIZE);
        const token = await issueSignedToken({
          pathname,
          operations: ["put"],
          allowedContentTypes: ALLOWED_CONTENT_TYPES,
          maximumSizeInBytes,
          validUntil: Date.now() + 10 * 60 * 1000,
        });
        return {
          token,
          urlOptions: {
            allowedContentTypes: ALLOWED_CONTENT_TYPES,
            maximumSizeInBytes,
            validUntil: Date.now() + 10 * 60 * 1000,
          },
        };
      },
    });
    return Response.json(result);
  } catch (error) {
    const message = error instanceof Error ? error.message : "Upload authorization failed.";
    return Response.json({ error: message }, { status: 400 });
  }
}
