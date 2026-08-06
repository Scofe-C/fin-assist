"""长驻服务进程与业务编排层。

services 负责全部 I/O，domain 一次也不碰 DB（docs/blocks/03-compute-api.md:182）。
"""
