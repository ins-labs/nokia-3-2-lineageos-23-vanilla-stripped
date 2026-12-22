# PROOF: CHK-INPUT-PIXEL

A15 is "Realtime = post-boot-chosen input -> pixel change; scripted taps/root shell insufficient". The harness's own QMP proof writes a frame sequence and an index around one input; the check reads that record and the frames it names. Each case removes one part of the evidence, or replaces the input with a guest-side tap.

Run on 2026-12-22 with `bash checks/fixtures/proof_input_pixel.sh` on this tree; the output is the check's own, pasted whole.

```
--- pass-control
    record:   /tmp/tmp.dZkid0SMrx/pass-control/qmp-evidence/index.txt: 6 lines
    before:   01-before-20261222T064912000000Z.png header match=0.931 (>= 0.88 is the page)
    input:    usb-tablet tap 600 480 1280 800
    after:    03-after-tap-20261222T064916000000Z.png target=Legal information row changed=61234 header match=0.212
    NOTE CHK-INPUT-PIXEL pointer probe before the tap moved 12 pixels at (600,480); the tap itself is the input A15 asks about
    NOTE CHK-INPUT-PIXEL the record and the frames are the lane's own: this check decides that an input was delivered into a page and that the page changed, not that a person chose the coordinate
    PASS CHK-INPUT-PIXEL a delivered input changed the page: 61234 pixels, header match 0.212 after, at /tmp/tmp.dZkid0SMrx/pass-control
    PROOF OK: exit 0 -
--- no-pre-frame
    record:   /tmp/tmp.dZkid0SMrx/no-pre-frame/qmp-evidence/index.txt: 5 lines
    input:    usb-tablet tap 600 480 1280 800
    after:    03-after-tap-20261222T064916000000Z.png target=Legal information row changed=61234 header match=0.212
    NOTE CHK-INPUT-PIXEL pointer probe before the tap moved 12 pixels at (600,480); the tap itself is the input A15 asks about
    NOTE CHK-INPUT-PIXEL the record and the frames are the lane's own: this check decides that an input was delivered into a page and that the page changed, not that a person chose the coordinate
    FATAL CHK-INPUT-PIXEL IP-PRE-FRAME index.txt records no frame before the input: A15's change has to be measured against a page that existed before anything was sent
    CHK-INPUT-PIXEL: no delivered input changed the page (IP-PRE-FRAME)
    PROOF OK: exit 1 IP-PRE-FRAME
--- page-not-drawn
    record:   /tmp/tmp.dZkid0SMrx/page-not-drawn/qmp-evidence/index.txt: 6 lines
    before:   01-before-20261222T064912000000Z.png header match=0.412 (>= 0.88 is the page)
    input:    usb-tablet tap 600 480 1280 800
    after:    03-after-tap-20261222T064916000000Z.png target=Legal information row changed=61234 header match=0.212
    NOTE CHK-INPUT-PIXEL pointer probe before the tap moved 12 pixels at (600,480); the tap itself is the input A15 asks about
    NOTE CHK-INPUT-PIXEL the record and the frames are the lane's own: this check decides that an input was delivered into a page and that the page changed, not that a person chose the coordinate
    FATAL CHK-INPUT-PIXEL IP-PAGE-NOT-DRAWN the frame before the input is not the page under test: About device header match=0.412, and this check reads A15's starting point as at least 0.88. A black frame, a launcher or a boot screen is not a page an input can be shown to have changed
    CHK-INPUT-PIXEL: no delivered input changed the page (IP-PAGE-NOT-DRAWN)
    PROOF OK: exit 1 IP-PAGE-NOT-DRAWN
--- no-input
    record:   /tmp/tmp.dZkid0SMrx/no-input/qmp-evidence/index.txt: 4 lines
    before:   01-before-20261222T064912000000Z.png header match=0.931 (>= 0.88 is the page)
    after:    03-after-tap-20261222T064916000000Z.png target=Legal information row changed=61234 header match=0.212
    NOTE CHK-INPUT-PIXEL the record and the frames are the lane's own: this check decides that an input was delivered into a page and that the page changed, not that a person chose the coordinate
    FATAL CHK-INPUT-PIXEL IP-NOT-QMP index.txt records no delivered tap: without the input route line there is no evidence an input was sent through the input device, which is what A15 asks for and what a guest-side script cannot provide
    CHK-INPUT-PIXEL: no delivered input changed the page (IP-NOT-QMP)
    PROOF OK: exit 1 IP-NOT-QMP
--- input-before-frame
    record:   /tmp/tmp.dZkid0SMrx/input-before-frame/qmp-evidence/index.txt: 6 lines
    before:   01-before-20261222T064912000000Z.png header match=0.931 (>= 0.88 is the page)
    input:    usb-tablet tap 600 480 1280 800
    after:    03-after-tap-20261222T064916000000Z.png target=Legal information row changed=61234 header match=0.212
    NOTE CHK-INPUT-PIXEL pointer probe before the tap moved 12 pixels at (600,480); the tap itself is the input A15 asks about
    NOTE CHK-INPUT-PIXEL the record and the frames are the lane's own: this check decides that an input was delivered into a page and that the page changed, not that a person chose the coordinate
    FATAL CHK-INPUT-PIXEL IP-ORDER index.txt sends the tap at line 1 and captures the pre-input frame at line 2: the input precedes the frame that is supposed to show what it was chosen on
    CHK-INPUT-PIXEL: no delivered input changed the page (IP-ORDER)
    PROOF OK: exit 1 IP-ORDER
--- no-post-frame
    record:   /tmp/tmp.dZkid0SMrx/no-post-frame/qmp-evidence/index.txt: 5 lines
    before:   01-before-20261222T064912000000Z.png header match=0.931 (>= 0.88 is the page)
    input:    usb-tablet tap 600 480 1280 800
    NOTE CHK-INPUT-PIXEL pointer probe before the tap moved 12 pixels at (600,480); the tap itself is the input A15 asks about
    NOTE CHK-INPUT-PIXEL the record and the frames are the lane's own: this check decides that an input was delivered into a page and that the page changed, not that a person chose the coordinate
    FATAL CHK-INPUT-PIXEL IP-POST-FRAME index.txt records no frame after the tap: a change that was never captured is not a change
    CHK-INPUT-PIXEL: no delivered input changed the page (IP-POST-FRAME)
    PROOF OK: exit 1 IP-POST-FRAME
--- no-change
    record:   /tmp/tmp.dZkid0SMrx/no-change/qmp-evidence/index.txt: 6 lines
    before:   01-before-20261222T064912000000Z.png header match=0.931 (>= 0.88 is the page)
    input:    usb-tablet tap 600 480 1280 800
    after:    03-after-tap-20261222T064916000000Z.png target=Legal information row changed=120 header match=0.212
    NOTE CHK-INPUT-PIXEL pointer probe before the tap moved 12 pixels at (600,480); the tap itself is the input A15 asks about
    NOTE CHK-INPUT-PIXEL the record and the frames are the lane's own: this check decides that an input was delivered into a page and that the page changed, not that a person chose the coordinate
    FATAL CHK-INPUT-PIXEL IP-NO-CHANGE the frame after the tap changed 120 pixels at the record's own luma threshold, and this check reads A15's pixel change as at least 5000: an input that moved nothing did not change the page
    CHK-INPUT-PIXEL: no delivered input changed the page (IP-NO-CHANGE)
    PROOF OK: exit 1 IP-NO-CHANGE
--- same-page
    record:   /tmp/tmp.dZkid0SMrx/same-page/qmp-evidence/index.txt: 6 lines
    before:   01-before-20261222T064912000000Z.png header match=0.931 (>= 0.88 is the page)
    input:    usb-tablet tap 600 480 1280 800
    after:    03-after-tap-20261222T064916000000Z.png target=Legal information row changed=61234 header match=0.930
    NOTE CHK-INPUT-PIXEL pointer probe before the tap moved 12 pixels at (600,480); the tap itself is the input A15 asks about
    NOTE CHK-INPUT-PIXEL the record and the frames are the lane's own: this check decides that an input was delivered into a page and that the page changed, not that a person chose the coordinate
    FATAL CHK-INPUT-PIXEL IP-SAME-PAGE the frame after the tap still matches the About device header at 0.930 (this check refuses at or above 0.5): the pixels moved and the page did not
    CHK-INPUT-PIXEL: no delivered input changed the page (IP-SAME-PAGE)
    PROOF OK: exit 1 IP-SAME-PAGE
--- guest-side-input
    record:   /tmp/tmp.dZkid0SMrx/guest-side-input/qmp-evidence/index.txt: 6 lines
    before:   01-before-20261222T064912000000Z.png header match=0.931 (>= 0.88 is the page)
    input:    usb-tablet tap 600 480 1280 800
    after:    03-after-tap-20261222T064916000000Z.png target=Legal information row changed=61234 header match=0.212
    NOTE CHK-INPUT-PIXEL pointer probe before the tap moved 12 pixels at (600,480); the tap itself is the input A15 asks about
    NOTE CHK-INPUT-PIXEL the record and the frames are the lane's own: this check decides that an input was delivered into a page and that the page changed, not that a person chose the coordinate
    FATAL CHK-INPUT-PIXEL IP-GUEST-SIDE-INPUT guest-input-after.txt shows the guest running `input tap`: A15 says a scripted tap or a root shell is insufficient, so a change the guest made itself is not the input->pixel evidence the row asks for
    CHK-INPUT-PIXEL: no delivered input changed the page (IP-GUEST-SIDE-INPUT)
    PROOF OK: exit 1 IP-GUEST-SIDE-INPUT
--- frame-missing
    record:   /tmp/tmp.dZkid0SMrx/frame-missing/qmp-evidence/index.txt: 6 lines
    before:   01-before-20261222T064912000000Z.png header match=0.931 (>= 0.88 is the page)
    input:    usb-tablet tap 600 480 1280 800
    after:    03-after-tap-20261222T064916000000Z.png target=Legal information row changed=61234 header match=0.212
    NOTE CHK-INPUT-PIXEL pointer probe before the tap moved 12 pixels at (600,480); the tap itself is the input A15 asks about
    NOTE CHK-INPUT-PIXEL the record and the frames are the lane's own: this check decides that an input was delivered into a page and that the page changed, not that a person chose the coordinate
    FATAL CHK-INPUT-PIXEL IP-FRAME-MISSING the pre-input frame 01-before-20261222T064912000000Z.png is missing or is not a PNG: the record names a frame the lane did not keep, and a named frame is the evidence
    CHK-INPUT-PIXEL: no delivered input changed the page (IP-FRAME-MISSING)
    PROOF OK: exit 1 IP-FRAME-MISSING
--- transport-error
    record:   /tmp/tmp.dZkid0SMrx/transport-error/qmp-evidence/index.txt: 7 lines
    before:   01-before-20261222T064912000000Z.png header match=0.931 (>= 0.88 is the page)
    input:    usb-tablet tap 600 480 1280 800
    after:    03-after-tap-20261222T064916000000Z.png target=Legal information row changed=61234 header match=0.212
    NOTE CHK-INPUT-PIXEL pointer probe before the tap moved 12 pixels at (600,480); the tap itself is the input A15 asks about
    NOTE CHK-INPUT-PIXEL the record and the frames are the lane's own: this check decides that an input was delivered into a page and that the page changed, not that a person chose the coordinate
    FATAL CHK-INPUT-PIXEL IP-INPUT-ERROR index.txt:3 records an input that did not happen: 02 move command error: closed
    CHK-INPUT-PIXEL: no delivered input changed the page (IP-INPUT-ERROR)
    PROOF OK: exit 1 IP-INPUT-ERROR
--- missing-record
    FATAL CHK-INPUT-PIXEL IP-EVIDENCE-MISSING /tmp/tmp.dZkid0SMrx/missing-record/qmp-evidence/index.txt is missing: A15 cannot be decided without the frame sequence around an input
    PROOF OK: exit 2 IP-EVIDENCE-MISSING

12/12 cases behaved
```
