# Suggest a change

Corrections, clearer wording, and new hard-case examples are welcome.

## What we need

Open an issue with:

1. The file, test, or section that is wrong or unclear
2. What it should say or do instead
3. A short made-up example that shows the problem

**Never post real leads, customer emails, phone numbers, CRM exports, or API keys in an issue or pull request.** Use `example.com` addresses and `555-01xx` phone numbers.

## Changing the code

1. Keep it free of dependencies: Python 3.10+ standard library only.
2. Keep the kit offline and read-only: no AI vendor SDKs, no API keys, no network calls, and never edit or delete the user's files.
3. Never report "pass" or "0 found" when a check was skipped. Report "couldn't check" and state why.
4. Keep all demo data clearly made up and labeled as made up.
5. Run all tests before opening a pull request:

```bash
python3 -m unittest discover -s tests
```
