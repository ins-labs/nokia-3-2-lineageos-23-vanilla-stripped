# console-stream smoke

Canned serial lines, fed to `scripts/console-stream.sh` in stages by `.github/workflows/stream-smoke.yml`
so that each event path fires once and lands in #logs: the stream opening, a flash-done milestone,
the first image console line, a boot-state change (updatable_crashing on), the first odsign keystore
error, boot_completed, and the stream closing.

It proves the two things that have failed twice: that the script is executable in a fresh checkout,
and that the step which runs it actually has SLACK_WEBHOOK_URL. It never boots anything.
