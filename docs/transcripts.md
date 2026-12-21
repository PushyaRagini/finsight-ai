# Earnings commentary sources

Earnings-call transcripts are usually copyrighted, and FinSight does **not** scrape them.
Management commentary comes from these sources, in this order:

1. **Your own transcripts** (optional). Set `FINSIGHT_TRANSCRIPTS_DIR` to a folder that
   holds one sub-folder per ticker, e.g. `transcripts/AAPL/2026-q4.json`. Only add files
   you have the right to use, such as a company's own published transcript.
2. **The company's earnings press release.** US companies file it with the SEC as
   Exhibit 99.1 to an 8-K under Item 2.02. It is public and free.
3. **Unavailable.** If neither exists, the memo says so plainly and does not guess.

## Transcript file format

```json
{
  "ticker": "AAPL",
  "title": "Q4 FY2026 earnings call",
  "event_date": "2026-10-30",
  "fiscal_period": "Q4 FY2026",
  "source_url": "https://investor.example.com/q4-2026-transcript",
  "publisher": "Example Inc. investor relations",
  "turns": [
    {"speaker": "Jane Doe", "role": "CEO", "text": "..."},
    {"speaker": "John Roe", "role": "CFO", "text": "..."}
  ]
}
```

See `examples/transcripts/DEMO/` for a synthetic example.
