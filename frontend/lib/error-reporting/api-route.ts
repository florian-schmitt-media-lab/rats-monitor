// Kopieren nach: lib/error-reporting/api-route.ts
//
// Ein-Zeiler für API-Route-Catch-Blöcke UND für inline-500-Branches: gibt 500
// zurück UND mailt den Dev.
//
// VORHER (jeder catch ein Mini-Boilerplate, leicht zu vergessen):
//
//   } catch (err) {
//     const message = err instanceof Error ? err.message : "Internal server error";
//     return NextResponse.json({ error: message }, { status: 500 });
//   }
//
// NACHHER:
//
//   } catch (err) {
//     return apiServerError(err, request, { route: "products-update" });
//   }
//
// Funktioniert auch für inline `if (dbError) return ...` Branches mit
// 500-Status — die sind sonst unsichtbar für instrumentation.ts, weil sie
// kein Throw sind, sondern ein normaler Return.
//
// WICHTIG für Envelope-SDKs (Supabase, AWS-SDK-v3, Resend v6+, ...):
//   Diese SDKs geben `{ data, error }` zurück. Das `error` ist KEIN
//   `instanceof Error` — es ist ein plain Object mit `.message`. Ohne
//   `user_message` würde apiServerError deshalb "Internal server error"
//   in den 500-Response schreiben statt der hilfreichen Original-Message.
//   In dem Fall IMMER `user_message` setzen — Beispiel siehe Doc-Comment unten.

import { NextResponse } from 'next/server';
import { reportServerError } from './server-reporter';

export interface ApiServerErrorContext {
  /** Kurzer kebab-case Identifier — z.B. "products-update", "orders-create" */
  route: string;
  /**
   * Optional override für die user-facing Fehler-Message im 500-Response.
   * Default ist `err.message` (falls `instanceof Error`) sonst "Internal server error".
   *
   * Pflicht bei Envelope-SDK-Errors (Supabase, AWS-SDK-v3, ...): die haben
   * zwar eine `.message`-Property, sind aber kein `Error`-Subclass, fallen
   * also auf "Internal server error" zurück. Beispiel:
   *
   *   if (dbError) {
   *     return apiServerError(dbError, request, {
   *       route: "products-create",
   *       user_message: `Failed to create product: ${dbError.message}`,
   *       custom_context: { step: "products-insert", sku: data.sku },
   *     });
   *   }
   */
  user_message?: string;
  /** Schritt im Code (z.B. "db-update", "storage-upload") + IDs zum Debuggen */
  custom_context?: Record<string, unknown>;
}

/**
 * Use in API-route `catch` blocks AND for inline-500 branches
 * (`if (dbError) return ...`) instead of hand-rolling a 500 + forgetting to
 * report. Returns a 500 NextResponse with `{ error: message }` AND fires
 * reportServerError so the dev gets an email. Never throws.
 *
 * Top-level catch (Throw aus dem Try):
 *   } catch (err) {
 *     return apiServerError(err, request, {
 *       route: "products-update",
 *       custom_context: { product_id: id },
 *     });
 *   }
 *
 * Inline-500 mit Envelope-Error (Supabase / AWS-SDK / ...):
 *   if (dbError) {
 *     return apiServerError(dbError, request, {
 *       route: "products-update",
 *       user_message: `Failed to update product: ${dbError.message}`,
 *       custom_context: { step: "products-update", product_id: id },
 *     });
 *   }
 *
 * Inline-500 für eine Invariant-Verletzung ohne echten Throw
 * (z.B. unerwartet leere Antwort von einem externen Service):
 *   if (!checkoutUrl) {
 *     return apiServerError(
 *       new Error(`Mollie returned empty checkoutUrl for payment ${payment.id}`),
 *       request,
 *       {
 *         route: "checkout",
 *         user_message: "Mollie did not return a checkout URL",
 *         custom_context: { mollie_payment_id: payment.id },
 *       }
 *     );
 *   }
 */
export function apiServerError(
  err: unknown,
  request: Request,
  ctx: ApiServerErrorContext
): NextResponse {
  const defaultMessage = err instanceof Error ? err.message : 'Internal server error';
  const message = ctx.user_message ?? defaultMessage;

  try {
    void reportServerError(err, {
      source: 'server-api',
      url: request.url,
      custom_context: { route: ctx.route, ...(ctx.custom_context ?? {}) },
    });
  } catch {
    // Never let the reporter break the response path.
  }

  return NextResponse.json({ error: message }, { status: 500 });
}
