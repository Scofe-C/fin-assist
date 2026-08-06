"""Adapters for external data sources.

The four protocols -- QuoteProvider, BarProvider, NewsProvider,
BrokerSyncProvider -- are defined in Unit 4. None of the eight design docs
give a single method signature, so they have to be designed rather than
transcribed.

The split into four is not aesthetics; it is forced by the free tiers. The
quote source and the historical source have to be different providers, not two
methods on one provider, because no free tier offers both.

Each provider gets a set of recorded fixtures covering malformed / empty / 429
/ 403. CI does zero network access.
"""
