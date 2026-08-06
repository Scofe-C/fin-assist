"""外部数据源适配层。

QuoteProvider / BarProvider / NewsProvider / BrokerSyncProvider 四个 protocol
在 Unit 4 定义（八份设计文档里没有给出任何方法签名，需要现设计）。
每个 provider 配一组录制 fixture，含畸形/空/429/403 四种，CI 零网络访问。
"""
