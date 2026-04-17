# Demo Playbook (15 minutes)

## Goal
Show product value fast: embeddable widget + admin workflow + CRM-ready lead capture.

## Demo setup
1. Start backend locally.
2. Open:
- `http://localhost:8002/static/demo.html`
- `http://localhost:8002/static/admin.html`
3. Keep both tabs side-by-side.

## Scenario 1: First contact to qualified lead (5 min)
1. In widget demo send a user question.
2. Show bot response in `SHOWCASE_SANDBOX=1` mode.
3. Trigger lead flow: provide name + phone.
4. Show lead appears in admin.

Expected outcome:
- Visitor dialogue works.
- Lead is captured and visible to manager.

## Scenario 2: Manager operations in admin panel (5 min)
1. Open dialogs and lead list.
2. Set lead priority, owner, tags.
3. Show timeline/history and status actions.

Expected outcome:
- Admin is not just settings page, but day-to-day ops workspace.

## Scenario 3: Integration readiness + embed (5 min)
1. Open `docs/EMBED_EXAMPLES.md`.
2. Show one-line embed.
3. Explain optional providers:
- LLM provider
- CRM webhooks
- Telegram notifications
- Avatar provider (optional)

Expected outcome:
- Product is deployable for both SMB and partner integrations.

## Q&A prompts for recruiter/partner
- How quickly can this be deployed for a new client?
- What is customizable per client?
- Which parts are on-prem ready?
- What remains in roadmap (video avatar live provider, etc.)?

