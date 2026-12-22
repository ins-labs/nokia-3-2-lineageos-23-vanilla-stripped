This lane wrote no alert-events.jsonl: the reader never ran, so there is nothing to
join. The check must refuse (exit 2, ALERT-NOT-RECORDED) rather than pass a lane with
no record. Kept in git as this file so the case exists in a fresh clone.
