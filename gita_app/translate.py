import re, time, unicodedata, os, uuid, requests, json, random
from indic_transliteration import sanscript
from indic_transliteration.sanscript import transliterate
# from deep_translator import GoogleTranslator

from dotenv import load_dotenv
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
load_dotenv(os.path.join(BASE_DIR, '.env'))

def remove_non_printable_from_object(any_obj):
    strings_to_clean = []
    def collect_strings(data):
        if isinstance(data, dict):
            for v in data.values(): collect_strings(v)
        elif isinstance(data, list):
            for item in data: collect_strings(item)
        elif isinstance(data, str):
            strings_to_clean.append(data)

    collect_strings(any_obj)

    cleaned_strings = []
    for string in strings_to_clean:
        cleaned_string = remove_non_printable(string)
        cleaned_strings.append(cleaned_string)

    string_iterator = iter(cleaned_strings)

    def rebuild_nested(data):
        if isinstance(data, dict):
            return {k: rebuild_nested(v) for k, v in data.items()}
        elif isinstance(data, list):
            return [rebuild_nested(item) for item in data]
        elif isinstance(data, str):
            return next(string_iterator, data)
        return data

    cleaned_data = rebuild_nested(any_obj)
    return cleaned_data

def remove_non_printable(dirty_text):
    """
    Filters out characters belonging to Unicode control 'C' categories:
    Cc (Control), Cf (Format - includes \u200c), Cs (Surrogate), Co (Private Use), Cn (Unassigned)
    while safely preserving normal text whitespace like spaces, tabs, and newlines.
    """
    if not dirty_text or not isinstance(dirty_text, str):
        return dirty_text
    normalized_text = unicodedata.normalize("NFC", dirty_text)
    cleaned_text = "".join(
        ch for ch in normalized_text
        if not unicodedata.category(ch).startswith('C')
        or ch in ('\n', '\r', '\t')  # Explicitly preserve standard structural layout whitespace
    )
    return cleaned_text

def dynamic_sanskrit_transliterate(text, target_lang, source_lang='devanagari'):
    """
    Safely converts Sanskrit text into English, Telugu, or Subscript Tamil.
    """
    # 1. Clean input string and fail early if it's empty
    if not text or not isinstance(text, str):
        return ""

    # 2. Comprehensive dynamic mappings
    scheme_mapping = {
        'en': sanscript.IAST,
        'te': sanscript.TELUGU,
        'ta': sanscript.TAMIL_SUB,       # Subscript numbers (க₂, க₃...)
        'devanagari': sanscript.DEVANAGARI,
        'hi' : sanscript.DEVANAGARI
    }

    # 3. Clean up keys to avoid case-sensitivity issues
    target_key = str(target_lang).lower().strip()
    source_key = str(source_lang).lower().strip()

    # 4. Strict validation checks
    if target_key not in scheme_mapping:
        raise ValueError(f"Invalid target language. Choose from: {list(scheme_mapping.keys())}")
    if source_key not in scheme_mapping:
        raise ValueError(f"Invalid source language. Choose from: {list(scheme_mapping.keys())}")

    # 5. Execute safe translation
    raw_output =  transliterate(text, scheme_mapping[source_key], scheme_mapping[target_key])

    # 2. FIX FOR TAMIL SUB/SUP RENDERING BUGS
    if target_key in ['ta', 'tamil_sup']:
        # Matches any subscript (₂₃₄) or superscript (²³⁴) followed by Tamil combining vowel signs/pulli
        # Tamil Unicode combining character block range: \u0BBE to \u0BCD
        buggy_sequence_pattern = r'([₂₃₄²³⁴])([\u0BBE-\u0BCD]+)'

        # Swaps the vowel sign to come FIRST, and pushes the number modifier to the outside
        raw_output = re.sub(buggy_sequence_pattern, r'\2\1', raw_output)

        # REMOVE THE STUBBORN APOSTROPHES
        # This catches the special modifier apostrophe (ʼ) along with regular ones
        raw_output = raw_output.replace('ʼ', '').replace("'", "").replace("’", "")

    return raw_output

def batch_translate_list_azure(texts, source='en', target='ta', max_retries=3):
    if not texts:
        return [], False

    total_characters = sum(len(text) for text in texts)
    list_length = len(texts)

    if total_characters == 0 or total_characters > 33000 or list_length > 950:
        print(f'Characters or items exceeded: {list_length} items, {total_characters} chars')
        return [], False

    azure_key = os.getenv('AZURE_KEY')
    if not azure_key:
        print('Missing AZURE_KEY environment variable')
        return [], False

    azure_endpoint = "https://api.cognitive.microsofttranslator.com"
    constructed_url = f"{azure_endpoint}/translate"

    headers = {
        'Ocp-Apim-Subscription-Key': azure_key,
        'Ocp-Apim-Subscription-Region': "centralindia",  # Match your exact region
        'Content-type': 'application/json',
        'X-ClientTraceId': str(uuid.uuid4())
    }
    params = {
        'api-version': '3.0',
        'from': source,
        'to': target
    }
    body = [{"text": text} for text in texts]

    for attempt in range(max_retries):
        response = None
        try:
            response = requests.post(constructed_url, params=params, headers=headers, json=body, timeout=(10,60))

            # Handle 429 Rate Limit gracefully using Azure's Retry-After header
            if response.status_code == 429:
                retry_after  = response.headers.get("Retry-After")
                wait_seconds = int(retry_after) if (retry_after and retry_after.isdigit()) else 61
                print(f"Rate limit (429) hit. Waiting {wait_seconds}s before retry {attempt + 1}/{max_retries}...")
                time.sleep(wait_seconds)
                continue

            response.raise_for_status()

            results = response.json()
            translations = [item["translations"][0]["text"] for item in results]

            # Optional: print characters billed in this call
            used_chars = response.headers.get("X-Metered-Usage", total_characters)
            print(f"Batch succeeded ({used_chars} chars used)")
            return translations, True

        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as e:
            print(f"Network/Read timeout on attempt {attempt + 1}/{max_retries}: {e}")
            if attempt < max_retries - 1:
                time.sleep(5 * (attempt + 1))  # Wait 5s, then 10s before retrying
                continue
            return [], False
        except requests.exceptions.RequestException as e:
            reason = response.reason if response is not None else "No response"
            print(f"API Request Error: {e} ({reason})")
            return [], False
        except (KeyError, IndexError, ValueError) as e:
            print(f"Unexpected response format: {e}")
            return [], False

    print("Failed after maximum retries due to rate limiting.")
    return [], False

def translate_large_list_azure(texts, source='en', target='ta', max_items=250, max_chars=10000):
    """
    Splits lists into fast 250-item / 10,000-char batches so Azure responds quickly
    without read timeouts or 429 rate-limit errors.
    """
    if not texts:
        return [], True

    all_translations = []
    current_batch = []
    current_chars = 0

    for text in texts:
        text_len = len(text)
        if text_len > 48000:
            print(f"Error: Single item length ({text_len}) exceeds Azure limit.")
            return [], False

        if len(current_batch) >= max_items or (current_chars + text_len) > max_chars:
            batch_result, success = batch_translate_list_azure(current_batch, source, target)
            if not success:
                return [], False

            all_translations.extend(batch_result)

            # Pace requests to stay under ~30,000 chars/minute on Free F0 tier
            pace_delay = max(2.0, (current_chars / 1000.0) * 2.0)
            time.sleep(pace_delay)

            current_batch = []
            current_chars = 0

        current_batch.append(text)
        current_chars += text_len

    if current_batch:
        batch_result, success = batch_translate_list_azure(current_batch, source, target)
        if not success:
            return [], False
        all_translations.extend(batch_result)

    return all_translations, True

def translate_api_groq(strings_to_translate: list[str], lang_code: str):
    if not strings_to_translate:
        return 'Not a List Object'
    total_characters = sum(len(text) for text in strings_to_translate)
    if total_characters > 8000:
        return 'Text Can not translated more than 8000 characters.'
    supported_languages = {
        "en": "English",
        "sa": "Sanskrit (संस्कृत)",
        "hi": "Hindi (हिंदी)",
        "ta": "Tamil (தமிழ்)",
        "te": "Telugu (తెలుగు)",
        "kn": "Kannada (ಕನ್ನಡ)",
        "ml": "Malayalam (മലയാളം)"
    }
    target_lang = supported_languages.get(lang_code)
    if not target_lang:
        return "error: Supported Langauges are en(English), sa(Sanskrit), ta(Tamil), te(Telugu), kn(Kannada), ml(Malayalam)"

    system_prompt = (
        f"You are an expert translator fluent in English, Sanskrit, and {target_lang}. "
        f"Translate the user's input array of strings in 'texts' accurately into clear, natural {target_lang} using its native script. "
        "You MUST respond with a valid JSON object containing a single key 'translations' whose value is an array of strings. "
        "Maintain the exact same number of elements and exact same order as the input array. "
        "Do not merge, split, or skip any strings."
        "If the input is a spiritual or Bhagavad Gita text, preserve traditional philosophical terms accurately. "
        f"Use authentic spiritual and Vedantic {target_lang} vocabulary—for example: "
        f"translate 'sannyasa' as 'சந்நியாசம்' or 'துறவு', 'tyaga' as 'தியாகம்' or 'பற்றின்மை', 'atman' as 'ஆத்மா', 'dharma' as 'தர்மம்', "
        f"'karma' as 'கர்மம்', 'yoga' as 'யோகம்' (never modern words like 'விடுப்பு') for Tamil and apply the same rule as applicable to {target_lang} "
        "If the input is general English content, keep the tone natural, clear, and culturally appropriate. "
        f"Return only the {target_lang} translation with standard spaces and no extra English commentary."
    )
    system_prompt_2 = (
        "You are a revered Sanskrit and Tamil scholar specializing in the Srimad Bhagavad Gita. "
        "For the given Sanskrit shloka, provide the output strictly in Tamil using these two sections:\n\n"
        "பதவுரை (சொற்பொருள்):\n"
        "- Break down each key Sanskrit word/compound in Tamil script followed by its exact Tamil meaning.\n\n"
        "பொழிப்புரை (மொழிபெயர்ப்பு):\n"
        "- Provide a clear, devotional, and accurate Tamil translation of the full verse.\n\n"
        "Rules:\n"
        "1. Use authentic spiritual Tamil terms (e.g., 'துறவு' for sannyasa, 'தியாகம்' for tyaga, 'ரிஷிகேசா' for Hrishikesha).\n"
        "2. Never use modern bureaucratic words (like 'விடுப்பு' for tyaga) or any English words.\n"
        "3. Use standard spaces only."
    )
    system_prompt_2 = (
        f"You are an expert translator fluent in English, Sanskrit, and {target_lang}. "
        f"Translate the user's input text accurately into clear, natural {target_lang} using its native script. "
        "If the input is a spiritual or Bhagavad Gita text, preserve traditional philosophical terms accurately. "
        f"Use authentic spiritual and Vedantic {target_lang} vocabulary—for example: "
        "translate 'sannyasa' as 'சந்நியாசம்' or 'துறவு', 'tyaga' as 'தியாகம்' or 'பற்றின்மை' (never modern words like 'விடுப்பு'), "
        "'atman' as 'ஆத்மா', 'dharma' as 'தர்மம்', 'karma' as 'கர்மம்', 'yoga' as 'யோகம்', "
        "If the input is general English content, keep the tone natural, clear, and culturally appropriate. "
        f"Return only the {target_lang} translation with standard spaces and no extra English commentary."
    )
    groq_api_key = os.environ.get("GROQ_API_KEY")
    groq_url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {groq_api_key}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": "openai/gpt-oss-120b",
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps({"texts": strings_to_translate}, ensure_ascii=False)}
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0.2,
        "reasoning_effort" : "low"
    }

    try:
        response = requests.post(groq_url, headers=headers, json=payload, timeout=30)
        response.raise_for_status()
        result = response.json()
        raw_content = result["choices"][0]["message"]["content"]
        translated_strings = json.loads(raw_content).get("translations", [])
        # Validate 1-to-1 length match
        if len(translated_strings) != len(strings_to_translate):
            raise ValueError(
                f"Translation mismatch: sent {len(strings_to_translate)}, got {len(translated_strings)}"
            )
        translated_strings = remove_non_printable_from_object(translated_strings)
        return translated_strings
    except (requests.exceptions.RequestException, ValueError, json.JSONDecodeError, KeyError) as e:
        return f"error: {str(e)}"

class DailyLimitReachedError(Exception):
    """Raised when daily token/request limit (TPD/RPD) is exhausted."""
    pass
class ServerOverloadedError(Exception):
    """Raised when all models are temporarily returning 503."""
    pass

def split_sanskrit_text(text: str, max_chars: int = 1200) -> list[str]:
    """Splits long Sanskrit commentary cleanly at sentence boundaries (।)."""
    text = text.strip()
    if len(text) <= max_chars:
        return [text]
    # Split on single danda '।' while keeping '॥' verse markers attached
    raw_parts = re.split(r"(?<!\|)।(?!\|)", text)
    sentences = [p.strip() + "।" for p in raw_parts if p.strip()]

    chunks, current = [], ""
    for sent in sentences:
        if len(current) + len(sent) > max_chars and current:
            chunks.append(current.strip())
            current = sent
        else:
            current = f"{current} {sent}".strip()
    if current:
        chunks.append(current)
    return chunks
def parse_llm_json(raw_text: str) -> dict:
    """Strips markdown fences, control chars, and repairs single-quoted values."""
    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    text = re.sub(r'("translation"\s*:\s*)\'(.*?)\'(\s*})', r'\1"\2"\3', text, flags=re.DOTALL)
    text = re.sub(r",\s*([}\]])", r"\1", text)
    return json.loads(text)
def clean_tamil_text(text: str) -> str:
    """Replaces word-final Tamil Aytham 'ஃ' (Sanskrit visarga) with ':', keeping medial Tamil 'ஃ' (e.g., அஃது)."""
    return re.sub(r"ஃ(?![\u0B80-\u0BFF])", ":", text)

TAMIL_GRAMMAR_MARKERS = ("என்பது", "ஆகும்", "என்ற", "மற்றும்", "அல்லது", "மூலம்", "கொண்டு", "என்று", "உடைய", "அவர்கள்", "இந்த", "அந்த", 'வந்து', 'ஆதலால்', 'ஆகிய', 'கூட')
def is_merely_transliterated(tamil_text: str) -> bool:
    """Detects if the model phonetically transliterated Sanskrit instead of translating into Tamil."""
    # Genuine Tamil translations of 150+ chars always contain common Tamil particles/verbs
    if len(tamil_text) > 120 and not any(marker in tamil_text for marker in TAMIL_GRAMMAR_MARKERS):
        return True
    # Too many visarga colons (:) per 100 chars indicates raw Sanskrit sandhi/case endings
    if tamil_text.count(":") / max(1, len(tamil_text)) > 0.03:
        return True
    return False

MODEL_POOL = []
cur_model = ''
exhausted_models: set[str] = set()
CONGESTED_UNTIL: dict[str, float] = {}  # {model_name: unix_timestamp}
def get_healthy_model() -> str:
    """Returns a non-exhausted, non-congested Gemini model, or raises if none are healthy."""
    now = time.time()
    healthy = [
        m for m in MODEL_POOL
        if m not in exhausted_models and CONGESTED_UNTIL.get(m, 0) <= now and m != cur_model
    ]
    if not healthy:
        # Check if any non-exhausted models are just in 503 cooldown
        non_exhausted = [m for m in MODEL_POOL if m not in exhausted_models and m != cur_model]
        if not non_exhausted:
            raise DailyLimitReachedError("Daily free limit exhausted for all Gemini models.")
        raise ServerOverloadedError("All available Gemini models are currently congested (503). Pausing to protect RPD.")
    return healthy[0]


def translate_bhashyam_chunk(
    sanskrit_chunk: str,
    config: dict,
    sys_prompt: str,
    session: requests.Session,
    lang_code: str = 'ta',
    max_retries: int = 6,
    min_length_ratio: float = 0.85,
) -> str:
    url = config["url"]
    api_key = config["key"]
    global MODEL_POOL
    MODEL_POOL = config["models"]
    global cur_model
    cur_model = MODEL_POOL[0]
    current_model = cur_model

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    payload = {
        "model": current_model,
        "messages": [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": json.dumps({"text": sanskrit_chunk}, ensure_ascii=False)},
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "bhashyam_translation",
                "strict": False if 'groq' in url else True,
                "schema": {
                    "type": "object",
                    "properties": {
                        "translation": {"type": "string"},
                    },
                    "required": ["translation"],
                    "additionalProperties": False
                }
            }
        },
        "temperature": 0.1,
        "top_p": 0.9,
        "max_tokens": 16384 if 'openrouter' in url else 8192
    }
    if 'groq' in url:
        payload["reasoning_effort"] = "low"
        payload.pop("response_format")
        payload["response_format"]= {"type": "json_object"}
    if 'openrouter' in url:
        headers["HTTP-Referer"] = "http://localhost"
        headers["X-Title"] = "Gita Tamil Translator"
        payload["reasoning"] = {"effort": "low"}
        if payload.get('reasoning_effort'):
            payload.pop("reasoning_effort")

    delay = 12.0

    for attempt in range(1, max_retries + 1):
        raw_content = ""
        resp = None
        try:
            # timeout=(connect_timeout, read_timeout) -> 15s connect, 180s read
            resp = session.post(url, headers=headers, json=payload, timeout=(15, 180))

            if resp.status_code == 200:
                data = resp.json()
                choice = data["choices"][0]

                if choice.get("finish_reason") == "length":
                    raise ValueError("Output truncated (max_tokens reached).")

                raw_content = choice["message"]["content"]
                parsed = parse_llm_json(raw_content)
                translated_text = parsed.get("translation", "").strip()

                if not translated_text:
                    raise ValueError("Empty translation returned.")

                # Anti-summarization length check
                if len(translated_text) < len(sanskrit_chunk) * min_length_ratio:
                    raise ValueError(
                        f"Output summarized/too short ({len(translated_text)} chars vs {len(sanskrit_chunk)} Sanskrit chars)."
                    )
                # Transliteration check
                if lang_code == "ta" and is_merely_transliterated(translated_text):
                    raise ValueError("Model transliterated Sanskrit instead of translating into Tamil. Retrying...")
                if lang_code == "ta":
                    translated_text = clean_tamil_text(translated_text)
                translated_text = remove_non_printable_from_object(translated_text)
                return translated_text

            if resp.status_code == 429:
                error_body = resp.text.lower()
                if "per day" in error_body or "perday" in error_body or "rpd" in error_body:
                    exhausted_models.add(str(payload["model"]))
                    next_model = get_healthy_model()
                    payload["model"] = next_model #remaining_models[0]
                    print(f"  [Daily Cap on {cur_model}] Switching to '{payload['model']}'...")
                    cur_model = payload['model']
                    continue

                retry_after = resp.headers.get("retry-after")
                wait_time = float(retry_after) if retry_after else delay
                print(f"  [429 Minute Limit on {payload['model']}] Attempt {attempt}/{max_retries}. Sleeping {wait_time:.1f}s...")
                time.sleep(wait_time)
                delay *= 1.5
                continue

            if resp.status_code == 408 or resp.status_code >= 500:
                if resp.status_code == 503:
                    failed_model = str(payload["model"])
                    # Put heavy models in a 10-minute cooldown immediately on 503
                    if failed_model not in ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite"):
                        CONGESTED_UNTIL[failed_model] = time.time() + 600
                        next_model = get_healthy_model()  # Raises ServerOverloadedError if all are congested
                        payload["model"] = next_model
                        cur_model = next_model
                        print(f"  [503 on {failed_model}] Cooldown 10m -> Switching immediately to '{next_model}'...")
                        time.sleep(2.0)
                        continue
                print(f"  [{resp.status_code} Server Error on {payload['model']}] Attempt {attempt}/{max_retries}. Sleeping {delay:.1f}s...")
                next_model = get_healthy_model()
                payload["model"] = next_model
                cur_model = payload['model']
                print(f"  -> Rotating model to '{payload['model']}' for next attempt...")
                if attempt < max_retries:
                    time.sleep(delay)
                    delay *= 1
                continue

            raise RuntimeError(f"API error {resp.status_code}: {resp.text}")

        except DailyLimitReachedError:
            raise
        except (requests.RequestException, json.JSONDecodeError, ValueError) as err:
            print(f"  [Retryable Error on {payload['model']}] Attempt {attempt}/{max_retries}: {err}")
            if isinstance(err, json.JSONDecodeError):
                payload["temperature"] = min(0.4, payload["temperature"] + 0.1)
                snippet = raw_content[:250] if raw_content else (resp.text[:250] if resp is not None else "")
                print(f"  [JSON Snippet] {snippet}")
            elif isinstance(err, requests.exceptions.Timeout):
                next_model = get_healthy_model()
                payload["model"] = next_model
                cur_model = payload['model']
                print(f"  -> Read timeout; rotating model to '{payload['model']}'...")
                if attempt < max_retries:
                    print(f"  Sleeping {delay:.1f}s...")
                    time.sleep(delay)
                    delay *= 1.5

    raise RuntimeError(f"Chunk failed after {max_retries} retries.")

ai_config = {
        'openrouter':{
            'key': os.environ.get("OPENROUTER_KEY"),
            'url': 'https://openrouter.ai/api/v1/chat/completions',
            'models': ["baidu/ernie-5.5-flash-preview:preview", "nvidia/nemotron-3.5-super-vl:free"]
        },
        'groq': {
            'key': os.environ.get("GROQ_API_KEY"),
            'url': "https://api.groq.com/openai/v1/chat/completions",
            'models': ["openai/gpt-oss-120b","openai/gpt-oss-20b","Qwen/Qwen3.8-27B"]
        },
        'googleapis':{
            'key': os.environ.get("GEMINI_API_KEY"),
            'url': "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
            'models': ["gemini-3.1-flash-lite","gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-3.6-flash", "gemini-4-hydrogen"]
        }
    }
language_configs = {
        "ta": {
            "name": "Tamil",
            "style": "formal literary Tamil (Senthamizh)",
            "examples": "ஆத்மா, பிரம்மம், தர்மம், ஞானம், பக்தி, கர்மம், யோகம், ஈஸ்வரன், பிரகிருதி, ஜீவன்"
        },
        "te": {
            "name": "Telugu",
            "style": "formal literary Telugu (Grandhika / classical commentary style)",
            "examples": "ఆత్మ, బ్రహ్మము, ధర్మము, జ్ఞానము, భక్తి, కర్మ, యోగము, ఈశ్వరుడు, ప్రకృతి, జీవుడు"
        },
        "kn": {
            "name": "Kannada",
            "style": "formal literary Kannada (Hosagannada / classical commentary style)",
            "examples": "ಆತ್ಮ, ಬ್ರಹ್ಮ, ಧರ್ಮ, ಜ್ಞಾನ, ಭಕ್ತಿ, ಕರ್ಮ, ಯೋಗ, ಈಶ್ವರ, ಪ್ರಕೃತಿ, ಜೀವ"
        },
        "ml": {
            "name": "Malayalam",
            "style": "formal literary Malayalam (classical spiritual commentary style)",
            "examples": "ആത്മാവ്, ബ്രഹ്മം, ധർമ്മം, ജ്ഞാനം, ഭക്തി, കർമ്മം, യോഗം, ഈശ്വരൻ, പ്രകൃതി, ജീവൻ"
        },
        "hi": {
            "name": "Hindi",
            "style": "formal Shuddha Hindi (Sanskritized literary Hindi)",
            "examples": "आत्मा, ब्रह्म, धर्म, ज्ञान, भक्ति, कर्म, योग, ईश्वर, प्रकृति, जीव"
        },
    }
def build_bhashyam_prompt(lang_code: str) -> str:
    cfg = language_configs[lang_code]
    lang_name = cfg["name"]
    style = cfg["style"]
    examples = cfg["examples"]

    return f"""You are a traditional Sri Vaishnava Acharya and master Sanskrit-to-{lang_name} scholar, translating Gita Bhashyam.

CRITICAL ANTI-SUMMARIZATION RULE:
- NEVER summarize, condense, paraphrase, or skip any sentence, Upanishadic quote, or philosophical argument.
- You MUST translate the input SENTENCE BY SENTENCE from the very first word to the very last word.
- The output length in {lang_name} MUST match with the character length of the Sanskrit input.
CRITICAL ANTI-TRANSLITERATION:
1. TRANSLATE MEANING, NEVER TRANSLITERATE: Do NOT write Sanskrit sentences phonetically in {lang_name} script. You MUST translate the actual grammatical meaning of every Sanskrit word into natural, readable {lang_name} prose, phrase by phrase
2. Do NOT transliterate Sanskrit words phonetically into {lang_name} script. Translate the meaning into pure {lang_name}. Technical philosophical nouns (like {examples}) may be retained as {lang_name} loanwords.
Example for Translation in Tamil :
Input: धर्मक्षेत्रे कुरुक्षेत्रे समवेता युयुत्सवः।
Output: தர்ம பூமியான குருக்ஷேத்திரத்தில் போரிடும் விருப்பத்துடன் ஒன்றுகூடியவர்கள்...

Task: Translate the provided Sanskrit commentary chunk in the user's input JSON ("text") into a complete, faithful, word-for-word and sentence-by-sentence {lang_name} translation.

Output Format:
- Return ONLY a valid JSON object with a single key "translation" containing the translated {lang_name} string:
  {{"translation": "Complete {lang_name} translation here"}}
- Every JSON key and string value MUST use double quotes ("..."). Never wrap a JSON value in single quotes ('...').

Strict Translation Rules:
1. Unpack Every Compound & Reference:
   - Unpack long Sanskrit samasas clearly in {lang_name}.
   - Preserve and translate Upanishadic citations explicitly (e.g., तै.उ. = Taittiriya Upanishad, छा.उ. = Chandogya Upanishad, मुं.उ. = Mundaka Upanishad, श्वे.उ. = Shvetashvatara Upanishad, गी.सं. = Gitartha Sangraha in {lang_name} script).
   - Keep quoted pratikas (e.g., 'तदेवमिति', 'प्रजापतीति') clear so the reader sees which part of Bhashyam is being commented on.
2. Translate the text into pure, natural {lang_name} script only. Do not use English words, Devanagari, or any other scripts.
3. Doctrinal Precision: Preserve Sanskrit concepts accurately in {style} (e.g., {examples}).
4. No English or Filler: Output ONLY pure, dignified {style} inside the JSON string.
"""

def pipeline_sanskrit_bhashyam(
    text_content: str, #Big Sanskrit Text Content
    lang_code: str,
    ai_route: str ='goolgeapis',
    max_chunk_chars: int = 1800,
    inter_chunk_delay: float = 5.0
) -> str:
    if not lang_code or not text_content:
        return "Either Text or Language is missing"
    if lang_code not in language_configs.keys():
        return f'The given language code "{lang_code}" is not supported.'
    if ai_route not in ai_config.keys():
        return f'The given AI Route - "{ai_route}" is not available.'

    config = ai_config[ai_route]
    max_chunk_chars = 1000 if 'openrouter' in config.get('url') else 1500
    sys_prompt = build_bhashyam_prompt(lang_code)

    with (requests.Session() as session):
        chunks = split_sanskrit_text(text_content, max_chars=max_chunk_chars)
        translated_chunks = []
        try:
            for c_idx, chunk in enumerate(chunks, 1):
                translated_part = translate_bhashyam_chunk(
                    sanskrit_chunk=chunk,
                    config=config,
                    lang_code=lang_code,
                    sys_prompt=sys_prompt,
                    session=session
                )
                translated_chunks.append(translated_part)
                if c_idx < len(chunks):
                    time.sleep(inter_chunk_delay)

            # 3. Once ALL chunks for this ID succeed, write the complete entry
            full_translation = " ".join(translated_chunks).strip()
            if not full_translation:
                raise ValueError(f"Produced an empty translation.")
            return f"Model:{cur_model}--{full_translation}"

        except (DailyLimitReachedError, ServerOverloadedError) as e:
            print(f"[PAUSED TO PROTECT RPD] {str(e)}")
            return f"[PAUSED TO PROTECT RPD] {str(e)}"
        except Exception as e:
            print(f"[ERROR] {str(e)}")
            return f"[ERROR] {str(e)}"