"""Version constants. Changing any of them changes the cache file name or the cache keys, so old
entries are never read (modules read these at call time, never at import)."""

SCHEMA = "doodlebug.query/1"
INDEX_SCHEMA = "doodlebug.index/1"
MEASURE_SCHEMA = "doodlebug.measure/1"
TRAIN_SCHEMA = "doodlebug.train/1"
STATUS_SCHEMA = "doodlebug.status/1"
RECORD_SCHEMA = "doodlebug.record/2"
RECORD_MAJORS = (1, 2)  # the record versions the reader accepts

CACHE_FORMAT = 2  # part of the cache file name
TOKENIZER_VERSION = 1  # part of every keyword entry's key

# Vector entries (the research's chunking constants; see semantic.py). Changing any of them, the
# keyword.normalize text the offsets refer to, or the pooling changes the vector key.
VECTOR_FORMAT = 1
DOC_WIN, DOC_STRIDE, DOC_MAXCH = 480, 416, 32  # tokens per chunk, step, chunks per blob
DOC_MAX_LEN = 512  # model max length for a chunk (window plus the path line and special tokens)
Q_MAX_A = 2048  # shape A: one query, truncated at this many tokens
Q_PIECE, Q_MAXPIECES = 480, 16  # shape B: pieces of at most this many tokens, at most 16
DEVICE, DTYPE = "cpu", "fp32"
CHUNKING = f"win{DOC_WIN}-stride{DOC_STRIDE}-max{DOC_MAXCH}-len{DOC_MAX_LEN}"
