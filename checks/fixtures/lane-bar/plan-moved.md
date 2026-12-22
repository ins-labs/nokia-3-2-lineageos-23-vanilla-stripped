# A plan the lock has never agreed with.
#
# checks/fixtures/proof_lane_bar.sh points the gate at this file with --rules-file to make the
# gate itself unsound (DRIFT). That is the one condition the lane override must not be able to
# step over: a lane admitted on numbers the gate could not produce is admitted on nothing. This
# is not a second plan and nothing reads it but that proof.

| # | Rule | Enforcement |
|---|---|---|
| A1 | No execution before Muhammad's explicit go | UNENFORCED |
