# ADR 0005: What "current" rent means

Status: accepted

The demo invoice is for February 2027 and is issued in advance, while "today" can be earlier
(December 2026). "Current" terms are evaluated at `max(today, latest invoiced month)`. Each invoice is
always compared with the terms in force for its own billing month, so a January 2027 rent change is
applied to invoices from January 2027 only. Superseded and scheduled terms are listed with evidence.
