# takecut

Corta grabaciones de una persona hablando **por frases**. Tú dices qué frases conservar; takecut las busca en una
transcripción de [whisper.cpp](https://github.com/ggml-org/whisper.cpp), corta en el silencio que las rodea, acorta
las pausas largas y exporta el video, la voz y los subtítulos sincronizados.

Todo funciona en tu equipo. Los originales solo se leen, nunca se modifican.

> Versión inicial (0.1). El formato de la lista de cortes todavía puede cambiar.

## Instalar

Necesitas Python 3.10 o superior, FFmpeg y whisper.cpp (`whisper-cli`) con un modelo ggml.

```bash
git clone https://github.com/Merchito12/takecut.git
cd takecut
uv tool install .   # o: pipx install .
```

## Usar

```bash
takecut transcribe intro.mov -m ~/models/ggml-large-v3-turbo.bin --dtw large.v3.turbo -l es
takecut words intro.json            # muestra las frases con su tiempo
takecut cut cut.json --render       # genera cut-output/
```

`cut.json` indica qué conservar. `after` elige una toma posterior y `text` corrige el subtítulo:

```json
{
  "clips": { "intro": { "media": "intro.mov", "transcript": "intro.json" } },
  "segments": [
    { "clip": "intro", "start": "Muchas demos", "end": "el lunes" },
    { "clip": "intro", "start": "Así lo", "end": "resolvemos", "after": 21.5 }
  ]
}
```

La lista completa de opciones y los límites están en el [README en inglés](README.md#cut-list).

## Licencia

[MIT](LICENSE)
