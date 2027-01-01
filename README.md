# JSONTidy

**Validate and format JSON without changing numeric precision.** A small strict
JSON CLI for configuration files, payload fixtures and CI checks. Python 3.10+;
no runtime dependencies.

## Install

```sh
python -m pip install git+https://github.com/borayeim-blip/jsontidy.git
jsontidy --version
```

From a local checkout: `python -m pip install .`.

## Validate

```sh
jsontidy validate examples/demo.json
# valid
```

Use a file or `-` for standard input. Invalid syntax, duplicate keys (including
escaped equivalents), NaN/Infinity/-Infinity, invalid UTF-8 and unpaired Unicode
surrogates are rejected. UTF-8 BOM, trailing commas and comments are not accepted.

## Format

```sh
jsontidy format examples/demo.json
jsontidy format examples/demo.json --compact
jsontidy format examples/demo.json --sort-keys --output formatted.json
```

Output defaults to stdout, two-space indentation and a trailing newline.
`--compact` removes extra whitespace; `--sort-keys` sorts object keys
recursively. Non-ASCII string characters are emitted as JSON Unicode escapes
for portability. Numeric tokens are retained **exactly**: large integers,
decimal precision, exponent notation and negative zero are not converted to
binary floats or silently rounded/overflowed. Valid JSON numbers such as
`1e999` are preserved as decimal notation; whether a downstream consumer
can represent them is outside JSONTidy's scope.

`--output` exclusively creates a new file after complete validation and
formatting. Existing paths (including symlinks) cannot be overwritten.
Interrupted writes can leave an incomplete new file; inspect any failed output
and choose another filename.

## Limits and security

Maximum input: 4 MiB UTF-8, maximum nested container depth: 64, maximum formatted
output: 16 MiB. Limits apply to files and stdin. Validation prints a fixed
success or diagnostic message, with line/column for malformed syntax; error
messages do not include raw JSON snippets, keys, values, or paths. Format
necessarily returns the JSON content itself; take care with sensitive payloads
and do not route it to public logs. This is not a JSON Schema validator.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Valid input or formatted output |
| 1 | Invalid JSON, unsupported Unicode, or configured size/depth limit exceeded |
| 2 | Invalid arguments, I/O failure, or output already exists |

## Development

```sh
python -m pip install .
python -m unittest discover -s tests -v
```

MIT © YEIM BORA.
