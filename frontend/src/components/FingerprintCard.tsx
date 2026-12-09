import React, { useEffect, useState } from 'react';
import { Fingerprint } from 'lucide-react';
import { getJSON, sendJSON } from '../api/client';
import { Btn, Card, CardHead, Field, Input, Note } from './ui';

interface BioState {
  device: string;
  phone: { available: boolean; on: boolean; why: string } | null;
  touch: { keys: { id: string; name: string; added: string }[] } | null;
}

const b64u = (s: string) =>
  Uint8Array.from(atob(s.replace(/-/g, '+').replace(/_/g, '/') + '==='.slice((s.length + 3) % 4)), (c) => c.charCodeAt(0));
const enc = (buf: ArrayBuffer) =>
  btoa(String.fromCharCode(...new Uint8Array(buf)))
    .replace(/\+/g, '-')
    .replace(/\//g, '_')
    .replace(/=+$/, '');

interface PrfResult {
  enabled?: boolean;
  results?: { first?: ArrayBuffer };
}

/** Make a passkey for this app, with Touch ID / Windows Hello, and get its PRF secret. */
async function makePasskey(pin: string): Promise<BioState> {
  const o = await sendJSON<{
    challenge: string;
    salt: string;
    rp: { id: string; name: string };
    user: { id: string; name: string; displayName: string };
    exclude: string[];
  }>('POST', '/bio/touch/begin');
  const prfIn = { eval: { first: b64u(o.salt) } };
  const cred = (await navigator.credentials.create({
    publicKey: {
      challenge: b64u(o.challenge),
      rp: o.rp,
      user: { id: b64u(o.user.id), name: o.user.name, displayName: o.user.displayName },
      pubKeyCredParams: [
        { type: 'public-key', alg: -7 },
        { type: 'public-key', alg: -257 },
      ],
      authenticatorSelection: { authenticatorAttachment: 'platform', userVerification: 'required', residentKey: 'preferred' },
      excludeCredentials: o.exclude.map((id) => ({ type: 'public-key' as const, id: b64u(id) })),
      extensions: { prf: prfIn } as AuthenticationExtensionsClientInputs,
    },
  })) as PublicKeyCredential | null;
  if (!cred) throw new Error('Cancelled.');
  let prf = (cred.getClientExtensionResults() as { prf?: PrfResult }).prf;
  if (prf && prf.enabled === false) throw new Error("This browser can't unlock with a fingerprint safely. Try Chrome or Safari.");
  let first = prf?.results?.first;
  if (!first) {
    // some browsers give the secret only when the passkey is used: use it once now
    const a = (await navigator.credentials.get({
      publicKey: {
        challenge: crypto.getRandomValues(new Uint8Array(32)),
        rpId: o.rp.id,
        allowCredentials: [{ type: 'public-key', id: cred.rawId }],
        userVerification: 'required',
        extensions: { prf: prfIn } as AuthenticationExtensionsClientInputs,
      },
    })) as PublicKeyCredential | null;
    prf = (a?.getClientExtensionResults() as { prf?: PrfResult } | undefined)?.prf;
    first = prf?.results?.first;
  }
  if (!first) throw new Error("This browser can't unlock with a fingerprint safely. Try Chrome or Safari, or keep the PIN.");
  return sendJSON<BioState>('POST', '/bio/touch/finish', {
    challenge: o.challenge,
    id: enc(cred.rawId),
    prf: enc(first),
    pin,
    name: navigator.userAgent.includes('Mac') ? 'Touch ID on this Mac' : 'Windows Hello on this PC',
  });
}

/** Unlock with a fingerprint instead of typing the PIN: on the phone, or Touch ID / Windows Hello on the laptop. */
export const FingerprintCard: React.FC<{ onToast: (m: string) => void }> = ({ onToast }) => {
  const [st, setSt] = useState<BioState | null>(null);
  const [pin, setPin] = useState('');
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');

  useEffect(() => {
    getJSON<BioState>('/bio')
      .then(setSt)
      .catch(() => undefined);
  }, []);
  if (!st) return null;

  const phone = st.device === 'phone';
  const on = phone ? Boolean(st.phone?.on) : Boolean(st.touch?.keys.length);
  const notHere = !phone && window.location.hostname !== 'localhost';
  const canPhone = phone && st.phone?.available;

  const turnOn = async () => {
    setProblem('');
    setBusy(true);
    try {
      setSt(phone ? await sendJSON<BioState>('POST', '/bio/phone/on', { pin }) : await makePasskey(pin));
      setPin('');
      setAsking(false);
      onToast('Fingerprint unlock is on. The PIN still works too.');
    } catch (e) {
      setProblem(
        e instanceof Error && e.name === 'NotAllowedError' ? 'Cancelled.' : e instanceof Error ? e.message : 'That did not work.',
      );
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card>
      <CardHead
        title={
          <span className="inline-flex items-center gap-2">
            <Fingerprint size={15} /> Fingerprint unlock
          </span>
        }
        sub={
          phone
            ? 'Unlock with your fingerprint or face instead of the PIN.'
            : 'Unlock with Touch ID or Windows Hello instead of the PIN.'
        }
      />
      <div className="mt-3 space-y-3 text-xs text-slate-700">
        {on ? (
          <>
            <p className="font-medium text-emerald-700">
              On{!phone && st.touch?.keys[0] ? `: ${st.touch.keys.map((k) => k.name).join(', ')}` : ''}.
            </p>
            <Btn
              busy={busy}
              onClick={async () => {
                setBusy(true);
                try {
                  setSt(await sendJSON<BioState>('POST', phone ? '/bio/phone/off' : '/bio/touch/forget', phone ? undefined : {}));
                  onToast('Fingerprint unlock is off. Use your PIN.');
                } finally {
                  setBusy(false);
                }
              }}
            >
              Turn off
            </Btn>
          </>
        ) : phone && !canPhone ? (
          <p className="text-slate-500">
            {st.phone?.why === 'none_enrolled'
              ? "Add a fingerprint in Android's settings first (Security > Fingerprint), then come back."
              : st.phone?.why === 'no_hardware'
                ? 'This phone has no fingerprint sensor.'
                : 'Update the hisabh app to use the fingerprint.'}
          </p>
        ) : notHere ? (
          <p>
            Fingerprints work at{' '}
            <a
              className="font-semibold text-indigo-600 hover:underline"
              href={`http://localhost:${window.location.port}/app/settings`}
            >
              localhost:{window.location.port}
            </a>
            . Open it there and turn it on.
          </p>
        ) : asking ? (
          <div className="max-w-xs space-y-2">
            <Field label="Your PIN, once" hint="It stays the key to your data; the fingerprint only brings it back.">
              <Input
                type="password"
                inputMode="numeric"
                autoComplete="current-password"
                value={pin}
                onChange={(e) => setPin(e.target.value)}
              />
            </Field>
            {problem && <p className="rounded-xl bg-rose-50 px-3 py-2 text-rose-700">{problem}</p>}
            <div className="flex gap-2">
              <Btn primary busy={busy} disabled={!pin} onClick={turnOn}>
                Next: touch the sensor
              </Btn>
              <Btn onClick={() => setAsking(false)}>Cancel</Btn>
            </div>
          </div>
        ) : (
          <Btn primary onClick={() => setAsking(true)}>
            Turn on
          </Btn>
        )}
        <Note>
          {phone
            ? "Your PIN is kept encrypted by Android's secure hardware and opens only with your finger. Adding a new fingerprint to the phone turns this off."
            : 'A passkey for hisabh on this computer unlocks your PIN after your finger. Nothing leaves this computer.'}{' '}
          Changing the PIN turns fingerprint unlock off; turn it on again after.
        </Note>
      </div>
    </Card>
  );
};
