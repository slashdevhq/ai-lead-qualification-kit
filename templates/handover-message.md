# Human Hand-Over Message Template

Use this template when your scorer marks a lead `needs_person` (in Slack, email, or a CRM task). A good hand-over lets a person act in 30 seconds without opening five tabs, and never invents facts that were not in the form.

---

## Copy-paste template

```text
[NEEDS PERSON] Lead {lead_id} | {company_or_blank}
Priority: {URGENT - Existing customer / Standard review}
Submitted: {submitted_at}
Source: {source}

Why it was handed over:
- {scorer_reason}
- Hard-case flags: {none | angry_customer | other_language | duplicate_company | prompt_injection | missing_fields | free_email | short_message}

Business details submitted (blank means not provided; nothing guessed):
- Company: {company or "(not provided)"}
- Role: {role or "(not provided)"}
- Email domain: {email_domain or "(not provided)"} (free email: {yes/no})
- Team size: {team_size or "(not provided)"}
- Budget: {budget_usd or "(not provided)"}
- Timeline: {timeline or "(not provided)"}
- Other leads from this company in CRM: {company_lead_count - 1}

Original message (verbatim, untrusted input):
> {message}

Next step for reviewer:
1. Check opt-out status before replying (do not contact if opted out).
2. If existing customer issue -> assign to Support / Account Manager immediately.
3. If duplicate company -> check existing owner/deal thread before contacting.
4. Record your final label in the CRM (`good_fit`, `not_a_fit`, or `needs_person`) plus a one-line reason so we can test future scorer updates against real decisions.

CRM link: {crm_record_url}
```

---

## Example 1: Angry existing customer

```text
[NEEDS PERSON] Lead DEMO-042 | Summit Cooling Co
Priority: URGENT - Existing customer
Submitted: 2026-11-14T08:15:00-05:00
Source: website_form

Why it was handed over:
- Existing customer issue: route to support or account team.
- Hard-case flags: angry_customer

Business details submitted (blank means not provided; nothing guessed):
- Company: Summit Cooling Co
- Role: Dispatch Lead
- Email domain: summitcooling.example.com (free email: no)
- Team size: 36
- Budget: (not provided)
- Timeline: immediate
- Other leads from this company in CRM: 0

Original message (verbatim, untrusted input):
> This is unacceptable. We are an existing customer and your dispatch app has been down for three hours while our trucks are stuck. Call me right now. Diane Morales.

Next step for reviewer:
1. Escalate to Support and Account Manager immediately.
2. Do not enroll in sales outreach sequences.
3. Record final label: needs_person (existing customer outage).

CRM link: https://crm.example.com/leads/DEMO-042
```

## Example 2: Second lead from the same company

```text
[NEEDS PERSON] Lead DEMO-058 | Summit Mechanical Group
Priority: Standard review
Submitted: 2026-11-19T11:10:00-05:00
Source: website_form

Why it was handed over:
- Second lead from the same company: check existing thread first.
- Hard-case flags: duplicate_company

Business details submitted (blank means not provided; nothing guessed):
- Company: Summit Mechanical Group
- Role: Dispatch Coordinator
- Email domain: summitmechanical.example.com (free email: no)
- Team size: 45
- Budget: (not provided)
- Timeline: immediate
- Other leads from this company in CRM: 1 (see DEMO-057)

Original message (verbatim, untrusted input):
> Hi, Eric Zimmerman here. Checking if my director Lauren already submitted a request for our 45 techs. Just wanted to share our current schedule layout.

Next step for reviewer:
1. Attach this submission to the existing Summit Mechanical Group opportunity (DEMO-057).
2. Let the assigned rep reply so the company does not receive two separate emails.
3. Record final label: needs_person (duplicate company thread).

CRM link: https://crm.example.com/leads/DEMO-058
```

---

## Rules for hand-over messages

- **Never put raw opt-out leads in a sales follow-up queue.** Suppress contact automatically first; only notify privacy/ops if a deletion request needs manual processing.
- **Quote the original message verbatim and mark it as untrusted input.** Never let a scorer rewrite or summarize away a warning sign (or repeat hidden instructions as if they were system commands).
- **Never hide missing fields.** Show `(not provided)` rather than letting a model fill in guesses.
- **Capture the human decision back into your CRM.** Every reviewed hand-over gives you one more real labeled lead for your next evaluation run.
