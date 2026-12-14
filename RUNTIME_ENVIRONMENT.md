# Середовище виконання Knowledge Guardian

Код, дані, результати і документація прототипу лежать у репозиторії. Середовище виконання (venv, кеш моделей, браузери для знімків екрана) лежить у постійній теці поза репозиторієм і не залежить від тимчасових тек сеансів. Перенесення виконано 11.12.2026; оцінювальний прогін при цьому не повторювали.

## 1. Розміщення

| Що | Типовий шлях | Змінна | Розмір |
|---|---|---|---|
| Корінь | `~/Library/Application Support/KnowledgeGuardian/` | `KG_RUNTIME` | 7,5 ГБ |
| venv (самодостатній, без `--system-site-packages`) | `$KG_RUNTIME/venv/` | `KG_VENV` | 1,9 ГБ |
| Кеш Hugging Face (Qwen, e5) | `$KG_RUNTIME/hf_home/` | `HF_HOME` | 5,1 ГБ |
| Браузери Playwright (лише для знімків екрана) | `$KG_RUNTIME/ms-playwright/` | `PLAYWRIGHT_BROWSERS_PATH` | 588 МБ |
| Порожня робоча тека хмарної умови | `$KG_RUNTIME/cloud_workdir/` (створюється за потреби) | `KG_CLOUD_WORKDIR` | 0 |
| Контрольна точка whisper `medium.pt` | `~/.cache/whisper/` (`$XDG_CACHE_HOME/whisper`, якщо задано) | `KG_WHISPER_DIR` | 1,4 ГБ |
| Базовий інтерпретатор для створення venv | `/Library/Frameworks/Python.framework/Versions/3.12/bin/python3` | `KG_PYTHON` | - |

Шлях містить пробіл, тому в командах його завжди беруть у лапки. Усі шляхи визначає `runtime_env.sh` (його підключають `setup_env.sh`, `run_demo.sh`, `run_experiments.sh`); для Python те саме робить `app/kg/config.py` (`RUNTIME`, `HF_HOME`, `WHISPER_DIR`, `CLOUD_WORKDIR`). Кожну змінну можна задати окремо, наприклад `KG_RUNTIME=/інша/тека ./setup_env.sh`, а потім ту саму змінну для запуску.

Whisper лишається в стандартній теці openai-whisper `~/.cache/whisper/`: вона вже постійна і поза репозиторієм, саме цей шлях записано в `config/kg_settings.json` і в записах прогонів, а копія не потрібна. `KG_SCRATCH` є застарілою змінною першої тимчасової збірки: якщо її задано, а `KG_RUNTIME` ні, використовується старе розміщення `$KG_SCRATCH/kgvenv`, `hf_home`, `ms-playwright`.

## 2. Встановлення з нуля

```bash
cd 07_Knowledge_Guardian
./setup_env.sh
```

Скрипт створює venv з `KG_PYTHON` (CPython 3.12.6, macOS arm64), встановлює точні версії з `requirements.lock.txt` і виконує `pip check`, встановлює Chromium для Playwright, завантажує Qwen і e5 за закріпленими ревізіями (лише safetensors, без `trust_remote_code`) і контрольну точку whisper medium, а наприкінці запускає `check_runtime.py`. Повторний запуск безпечний: наявний venv використовується повторно, пакети з потрібною версією не перевстановлюються, моделі й браузер завантажуються лише за відсутності, whisper перевіряється за SHA-256 з адреси в `whisper._MODELS`. Для Hugging Face і whisper скрипт надсилає загальний User-Agent `academic-reference-checker/1.0 (generic client)`; pip і Playwright використовують власні стандартні User-Agent без персональних даних.

Перевірка без мережі в будь-який момент (пакети, хеші всіх файлів моделей, whisper, браузери; `--fast` пропускає хешування):

```bash
source ./runtime_env.sh && "$KG_VENV/bin/python" -I check_runtime.py
```

## 3. Запуск

```bash
cd 07_Knowledge_Guardian
bash run_demo.sh                  # http://localhost:8501, офлайн (HF_HUB_OFFLINE=1, TRANSFORMERS_OFFLINE=1)
KG_PORT=8502 bash run_demo.sh     # якщо порт 8501 зайнятий
./run_experiments.sh              # тести, оцінювальний набір, знімки екрана (лише для нового оцінювального прогону)
```

Ручні команди спочатку виконують `source ./runtime_env.sh`, а потім викликають `"$KG_VENV/bin/python"` (приклади в `README.md`, `MOBILE_ACCESS.md`, `DEMO_SCENARIO.md`).

## 4. Закріплені версії і моделі

Python 3.12.6 (python.org framework build). `requirements.lock.txt`: 92 дистрибутиви, замикання залежностей `requirements.txt` з версіями першого робочого середовища. Основні: mlx 0.32.5, mlx-metal 0.32.5, mlx-lm 0.32.2, torch 2.12.0, openai-whisper 20250625, numpy 2.4.6, numba 0.65.1, tiktoken 0.13.0, sentence-transformers 6.3.0, transformers 5.27.0, tokenizers 0.23.3, huggingface_hub 2.7.0, safetensors 0.8.0, streamlit 1.68.0, playwright 1.66.0, pytest 9.0.3.

| Модель | Ревізія | Основні файли, SHA-256 |
|---|---|---|
| `mlx-community/Qwen2.5-7B-Instruct-4bit` | `c26a38f6a37d0a51b4e9a1eb3026530fa35d9fed` | `model.safetensors` (4 284 346 255 байт) `86110f368236b53cf4c2336f991a85703b17bcc60bb75f292b4002ec0219f071`; усього 10 файлів |
| `intfloat/multilingual-e5-base` | `d128750597153bb5987e10b1c3493a34e5a4502a` | `model.safetensors` (1 112 201 288 байт) `a18a44fad1d0b46ded15928144138cff1135d5cc8233bdd90be5f18822de09a7`; `tokenizer.json` `62c24cdc13d4c9952d63718d6c9fa4c287974249e16b7ade6d5a85e7bbb75626`; `sentencepiece.bpe.model` `cfc8146abe2a0488e9e2a0c56de7952f7c11ab059eca145a0a727afce0db2865`; усього 14 файлів |
| openai-whisper `medium` | `medium.pt` | `345ae4da62f9b3d59415adc60127b97c714f32e89e936602e85993674d08dcb1` (хеш з адреси в `whisper._MODELS`) |

Решту файлів знімків (конфігурації, словники) `check_runtime.py` перевіряє за git-ідентифікатором (SHA-1) з `trees/<ревізія>.json`. Playwright 1.66.0 потребує `chromium-1259` (Chrome for Testing 160.0.8195.19), `chromium_headless_shell-1259` і `ffmpeg-1013`.

## 5. Виконана перевірка (11.12.2026, 19:21-19:37 UTC)

| Перевірка | Результат |
|---|---|
| Старе середовище | venv у тимчасовій теці сеансу, `--system-site-packages`, Python 3.12.6; із 92 потрібних дистрибутивів 61 лежав у venv, а 31 брався із системних site-packages (torch, openai-whisper, numpy, numba, tiktoken, pytest та їх залежності); у користувацьких site-packages лише PyYAML 6.0.3, затінений PyYAML 6.0.4 з venv |
| Новий venv | самодостатній; 92/92 збігаються з `requirements.lock.txt`; `pip check`: "No broken requirements found"; файли 93 дистрибутивів (30 744 файли за хешами RECORD) побайтно збігаються зі старим середовищем |
| Завантаження | 31 пакет, раніше взятий із системних site-packages, завантажено з PyPI (близько 150 МБ, зокрема torch 88,0 МБ і llvmlite 37,2 МБ); решта з кешу pip; openai-whisper зібрано з sdist локально; моделі й браузери не завантажувалися |
| Копіювання моделей і браузерів | клони APFS (`cp -c -p -R`), вільне місце зменшилося лише приблизно на 13 МБ; `hf_home`: 83 записи, 30 файлів, 28 відносних символьних посилань, 5 430 841 710 байт, 0 відмінностей від оригіналу; `ms-playwright`: 676 записів, 350 файлів, 0 відмінностей; з копії видалено застарілий запис `.links`, що вказував на старий venv |
| `setup_env.sh` повторно | 13 с, нічого не завантажено, `check_runtime.py`: усі перевірки пройдено (Qwen 10 файлів і e5 14 файлів: хеш вмісту = назва blob = trees json; whisper medium = хеш з адреси; браузери встановлено) |
| `bash run_demo.sh` з теки проєкту | порт 8502, бо 8501 зайняла вже запущена автором демонстрація зі старого venv; `GET /` -> 200, `/_stcore/health` -> "ok"; процес завантажив бібліотеки лише з нового venv; `HF_HOME` новий, `HF_HUB_OFFLINE=1` |
| Моделі (синтетичні входи, читання старих тек заборонено через `sandbox-exec`) | Qwen завантажено за 3,4 с, відповідь: "Забезпечує досвідчений контроль та дослідження обладнання, що зменшує ризик необхідності непланових зупинок."; e5 на MPS: вектори 2 x 768, норми 1,0, косинус двох схожих речень 0,9328; whisper medium на MPS, синтетичне мовлення `say -v Lesya` "Після переналагодження лінії оператор перевірив датчик і запустив пробну партію." розпізнано як "Після переналогодження лінії оператор перевірив датчик і запостив пробну парцію." (три слова з помилками) |
| Chromium з нового `PLAYWRIGHT_BROWSERS_PATH` | запуск без помилок, `/_stcore/health` -> 200 "ok" |
| Тести `tests/` новим venv | 46 passed за 5,72 с |
| Доказові файли | маніфест SHA-256 `results/`, `datasets/`, `config/` (870 файлів) до і після: 869 без змін; змінено лише `datasets/generation_scripts/README.md` (доданий рядок про історичні шляхи); `demo/` (46 файлів) без змін; запуск демонстрації нічого не записав у `datasets/` чи `results/` |

Під час перевірки моделей macOS створив близько 6 ГБ нових файлів підкачки (на машині вже було близько 34 ГБ підкачки, і паралельно працювала демонстрація автора з моделями), тому вільне місце тимчасово зменшилося приблизно з 25 ГБ до 16-17 ГБ. Підкачкою керує система; власні нові файли перенесення займають близько 1,9 ГБ (venv) і 0,13 ГБ (приріст кешу pip).

## 6. Старе тимчасове середовище

Старі файли не видалено, бо вони потрібні вже запущеній демонстрації (порт 8501) і як запасний варіант (`KG_SCRATCH`). Після зупинки цієї демонстрації їх можна видалити:

| Тека | Розмір | Фактично звільниться |
|---|---|---|
| `<TMP>/kgvenv` | 1,2 ГБ | близько 1,2 ГБ |
| `<TMP>/hf_home` | 5,1 ГБ | майже нічого: блоки спільні з клоном APFS |
| `<TMP>/ms-playwright` | 588 МБ | майже нічого: блоки спільні з клоном APFS |
| `<TMP>/kg_claude` | 0 (порожня) | 0 |

```bash
rm -rf "<TMP>/kgvenv"
rm -rf "<TMP>/hf_home"
rm -rf "<TMP>/ms-playwright"
rmdir "<TMP>/kg_claude"
```

Дублікатів whisper немає: використовується наявна `~/.cache/whisper/medium.pt`. Файл `~/.cache/whisper/large-v3.pt` (2,9 ГБ, від 27.05.2026) прототип не використовує; його не змінювали. Тимчасова тека сеансу може зникнути після перезавантаження, але середовище в `KG_RUNTIME` від неї не залежить. Шляхи до старої теки лишаються лише в історичних записах (`results/**/environment.json`, `datasets/generation_scripts/`), які не змінюються.
