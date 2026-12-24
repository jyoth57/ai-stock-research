import { useState } from 'react'
import { ShieldCheck, LockKeyhole } from 'lucide-react'
import type { AuthStatus } from '@/services/api'

export default function LoginScreen({ status }: { status: AuthStatus }) {
  const [analyticsConsent, setAnalyticsConsent] = useState(false)
  const loginUrl = `/api/auth/login?analytics_consent=${analyticsConsent ? 'true' : 'false'}`

  return (
    <main className="flex min-h-screen items-center justify-center bg-bg px-5 py-10">
      <section className="w-full max-w-md space-y-6">
        <div>
          <div className="mb-4 flex h-10 w-10 items-center justify-center rounded-lg bg-accent text-white"><LockKeyhole size={18} /></div>
          <h1 className="text-xl font-semibold text-text-primary">Sign in to QuantAI</h1>
          <p className="mt-1 text-sm text-text-muted">Continue with your IBM / Cloud Pak identity.</p>
        </div>
        {!status.database_ready ? (
          <div className="rounded-md border border-bear/30 bg-bear-dim p-4 text-sm text-text-primary">
            PostgreSQL is unavailable. The application administrator must start the database before sign-in can continue.
          </div>
        ) : status.missing_fields.length > 0 ? (
          <div className="rounded-md border border-gold/30 bg-gold-dim p-4 text-sm text-text-primary">
            SSO setup is incomplete. Missing settings: {status.missing_fields.join(', ')}.
          </div>
        ) : (
          <>
            <label className="flex items-start gap-3 rounded-md border border-border p-3 text-xs text-text-secondary">
              <input type="checkbox" checked={analyticsConsent} onChange={(event) => setAnalyticsConsent(event.target.checked)} className="mt-0.5 accent-accent" />
              <span><ShieldCheck size={13} className="mr-1 inline text-accent" />Allow masked-IP and in-app usage analytics. IPs are truncated to a network prefix, and no external GeoIP lookup is used. This is optional.</span>
            </label>
            <a href={loginUrl} className="flex h-10 items-center justify-center rounded-md bg-accent px-4 text-sm font-medium text-white hover:bg-blue-500">
              Continue with IBM / Cloud Pak
            </a>
          </>
        )}

        <p className="text-xs text-text-muted">Analytics are stored in PostgreSQL and visible only to configured administrators. Sign-in itself does not grant analytics consent.</p>
      </section>
    </main>
  )
}
