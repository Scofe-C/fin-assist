"""Adapters for external data sources.

The design names four protocols -- QuoteProvider, BarProvider, NewsProvider,
BrokerSyncProvider -- and gives a method signature for none of them, so they
have to be designed rather than transcribed. Only QuoteProvider is defined
here, and deliberately.

The split into four is not aesthetics; it is forced by the free tiers. The
quote source and the historical source have to be different providers, not two
methods on one provider, because no free tier offers both.

But `providers/` is the one abstraction point in this codebase, and it earns
that only because there are at least two real implementations behind it.
QuoteProvider has them today: Finnhub and Binance. The other three would have
zero, and an interface with no implementation is exactly the speculative
abstraction this project forbids -- its shape would be guessed, and then
changed the moment a real feed arrived behind it. Each of the other three
lands with its first real consumer: BarProvider with ingest_poll, NewsProvider
with the news pipeline, BrokerSyncProvider with broker import.

Unit 11 adds two REST sources -- binance_rest for crypto history, frankfurter
for FX -- and still no BarProvider: the equity source is gated on a credential,
so the Protocol would have one implementation and its shape would be guessed
from that one. It lands with Alpaca. What did land is `ProviderBar`, a frozen
row, and `get_json`, which is the only place in this package that speaks HTTP.

Each provider gets a set of recorded fixtures. CI does zero network access.
Two things learned from actually recording them, both in fixtures/providers/:

  - the fixture for an authentication failure is not a set of frames. Finnhub
    refuses the HTTP upgrade with 401, so there is no frame to record; the
    status code is the whole observation.
  - stream.binance.com answers with HTTP 451 from some jurisdictions.
    data-stream.binance.vision speaks the same protocol and does not.
  - the Finnhub free tier does serve `BINANCE:` symbols, which is what let its
    fixture be captured without waiting for a US session to open.
"""
