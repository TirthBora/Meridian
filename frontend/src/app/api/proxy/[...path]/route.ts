import { NextRequest } from "next/server";
import { handleProxyRequest } from "@/server/proxy";

// Never cache or statically optimise proxied API responses.
export const dynamic = "force-dynamic";
export const runtime = "nodejs";

interface RouteParams {
  params: { path: string[] };
}

export async function GET(request: NextRequest, { params }: RouteParams): Promise<Response> {
  return handleProxyRequest(request, params.path);
}

export async function POST(request: NextRequest, { params }: RouteParams): Promise<Response> {
  return handleProxyRequest(request, params.path);
}

export async function PATCH(request: NextRequest, { params }: RouteParams): Promise<Response> {
  return handleProxyRequest(request, params.path);
}
