import { NextRequest } from "next/server";
import { handleProxyRequest } from "@/server/proxy";

interface RouteParams {
  params: {
    path: string[];
  };
}

export async function GET(
  request: NextRequest,
  { params }: RouteParams
): Promise<Response> {
  return handleProxyRequest(request, params.path);
}

export async function POST(
  request: NextRequest,
  { params }: RouteParams
): Promise<Response> {
  return handleProxyRequest(request, params.path);
}

export async function PATCH(
  request: NextRequest,
  { params }: RouteParams
): Promise<Response> {
  return handleProxyRequest(request, params.path);
}

export async function DELETE(
  request: NextRequest,
  { params }: RouteParams
): Promise<Response> {
  return handleProxyRequest(request, params.path);
}
