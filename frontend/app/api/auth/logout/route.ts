import { NextRequest } from 'next/server'
import { clearAuthCookie } from '@/lib/auth'
import { apiServerError } from '@/lib/error-reporting/api-route'

export async function POST(request: NextRequest) {
  try {
    await clearAuthCookie()
    return Response.json({ success: true })
  } catch (error) {
    return apiServerError(error, request, { route: 'auth-logout' })
  }
}
