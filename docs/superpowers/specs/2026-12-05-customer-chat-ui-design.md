# Customer chat UI (Zen) — short design

Date: 2026-12-05. Branch `feat/ui-frontend`, PR into `dev`. Code freeze 16:30.

## Intent

Turn `/` from a plain form into the Sales Agent chat from `CODEX_BUILD_PROMPT.md`: an avatar stage on the left and a chat card on the right, in the Zen palette. It is the screen judges see first, so it must look finished and must behave exactly like today's chat.

## Goals

- Same backend calls and behaviour as the current `frontend/app/page.tsx`: `POST /conversation`, `/conversation/attachment`, `/conversation/{token}/clarify`, price choices, status-link restore (`#rfq=`), park on leave.
- Every reply status renders: `quoted` (Quotation card), `price_choice` (revised price with Accept / Decline), `escalated` (Escalation card with status link), `clarification` / `parked` (Sales Agent question plus the fields still unconfirmed), `received`, `declined`, `off_topic`, and request errors (inline error with Retry).
- Avatar states driven by the chat: Idle, Listening (Customer typing), Thinking (request in flight), Speaking (reply typing in); a nod when the Customer sends.

## Non-goals (cut for time)

Arrival hero and welcome sequence, EN / BM / 中文 switch and per-message actions, voice and captions controls, `/review` and `/evaluation` changes, the 7b sections, the 3D avatar.

## Anti-goals

- The frontend never calculates, rounds or animates a price; it shows the API's strings.
- No UI word from the avoid lists in `GLOSSARY.md` (no "assistant", "client", "flag", "alert", "bot").
- `/review` must look and work as before.

## Approaches

1. **Restyle on the real API (picked).** Keep the existing request logic, replace the markup. One code path, nothing to swap later.
2. Mock-first per the prompt's section 6, then swap to the real API. Rejected: section 6's contract does not match the backend (no Decline, Parked RFQ, price choice or contact fields), so it would be written twice.
3. Leave the page and only reskin CSS. Rejected: cannot produce the two-column avatar layout or the cards.

## Decided with Yap

- No design files exist: build the Zen tokens from the prompt's hex values; the robot is an inline SVG placeholder.
- Scope: only `/` chat and avatar.
- `page.tsx` is Yap's now and may be rewritten.

## Builder calls

- Styles in `frontend/app/zen.css`, scoped under `.zen-chat`, so `/review` keeps `globals.css`. `main` widens only on this page.
- Contact details (company name, email) are asked inside the chat card before the first RFQ, because `/conversation` requires them.
- Icons: `lucide-react` (only new dependency). Motion in CSS; every animation has a `prefers-reduced-motion` fallback. Agent text types in word by word (90 ms); reduced motion shows it at once.
- While a request runs: the step line (Reading RFQ → Matching part → Pricing from ERP → Checking 8 Policy Rules) advances on a timer, because the backend does not stream progress; it is decorative.
