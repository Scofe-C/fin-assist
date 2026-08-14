"""The tool layer. Validate, call a service, serialize -- and nothing else.

`registry` owns registration, schema emission, invocation and the size cap.
`impl` holds the tools themselves, which are thin enough that the interesting
part of each one is its description: the description is what the model reads to
decide whether to call it, and a vague one is the most common cause of a tool
that never gets used.
"""
