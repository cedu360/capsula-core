# Native — Compressor Capsula CM (motor real)

`capsula_cm` é o compressor de contexto ("CM direto, 9 Reinos") do Capsula.
Bate `gzip -9` e `xz` em texto/código (medido), com round-trip bit-idêntico.

## Uso (CLI)

```
capsula_cm enc <entrada>   <saida.ccm>
capsula_cm dec <saida.ccm> <saida_restaurada>
```

## Build (Windows, w64devkit / g++)

```
g++ -O3 -o capsula_cm.exe capsula_cm.cpp -pthread
```

## Build (Linux/macOS)

```
g++ -O3 -o capsula_cm capsula_cm.cpp -pthread
```

O `CapsulaCMEngine` (em `capsula/core/capsula_cm_engine.py`) localiza o binário
automaticamente nesta pasta (`native/`). Se você recompilar, mantenha o nome
`capsula_cm.exe` (Windows) ou `capsula_cm` (Unix).

## Benchmark de referência (corpus: 800 KB de código-fonte real)

| método       | tamanho  | ratio |
|--------------|----------|-------|
| **capsula_cm** | 113.189 | **14.1%** |
| xz / lzma    | 144.376  | 18.0% |
| gzip -9      | 180.903  | 22.6% |
| motor antigo | 1.042.585| 130.0% (expandia) |
