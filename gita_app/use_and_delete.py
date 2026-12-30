# Helper File to Inject the YouTube link
import os, csv, ast, json, requests, copy

from sqlalchemy import create_engine, text, Table, MetaData, func
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.orm.attributes import flag_modified
from models import Chapter, Student, Verse, AcharyaComment, Comment, QuizQuestion, QuizQuestionTamil, GlossaryFaq, BgQuiz

from translate import batch_translate_list_azure, translate_large_list_azure, dynamic_sanskrit_transliterate, remove_non_printable_from_object

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

def yt_inject_db():
    csv_folder = os.path.join(BASE_DIR, "static", "csv_files")
    files = os.listdir(csv_folder)
    for file in files:
        if file.startswith("BG_"):
            csv_path = os.path.join(csv_folder, file)
            with open(csv_path, newline="", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                rows = list(reader)
            print(f'Writing Glossary for {file} to database')
            print('=='*30)
            chapter_ini = 1
            for index, row in enumerate(rows):
                ch = int(row.get('Chapter'))
                ver = int(row.get('Verse'))
                new_glossary = GlossaryFaq(
                    chapter = ch,
                    verse = ver,
                    type = row.get('type'),
                    question = ast.literal_eval(row.get('question')),
                    answer = ast.literal_eval(row.get('answer'))
                )
                db.add(new_glossary)
                if ch != chapter_ini:
                    print(f'data added for Chapter - {chapter_ini}')
                    chapter_ini = chapter_ini + 1

            db.commit()
            print('**' * 30)

def db_operations ():
    base_file = []
    if not base_file:
        print('Exiting the Function db_operations Without Execution')
        return None
    table = GlossaryFaq
    chapter_num = 18
    lang = 'hi'

    glossary = db.query(table).where(table.type == 'glossary').order_by(table.id).all()
    db_data = [{
        k: v for k, v in q.__dict__.items() if not k.startswith('_')
    } for q in glossary]
    print(len(glossary), db_data[:1])
    glossary_map = {item.id: item for item in glossary}
    updated_ids = []
    is_modified = False
    for idh, item in enumerate(base_file):
        idx = item.get('id')
        record = glossary_map.get(idx)
        if record:
            if not record.answer.get('ta'):
                record.answer['ta'] = item['answer']['ta']
                is_modified = True
            if not record.answer.get('te'):
                record.answer['te'] = item['answer']['te']
                is_modified = True
            if not record.answer.get('hi'):
                record.answer['hi'] = item['answer']['hi']
                is_modified = True
            if is_modified:
                flag_modified(record,'answer')
                updated_ids.append(idx)
            else:
                is_modified = False
        else:
            is_modified = False
            print(f"ID not found in DB: {idx}")
    if updated_ids:
        print(f"Updated {len(updated_ids)} records:")
        db.commit()
    return True

def export_data ():
    lang = 'ta'
    count = 0
    input_file = os.path.join(BASE_DIR, 'static', 'json_files', f'quiz_ta_db.json')
    with open(input_file, "r", encoding="utf-8") as f:
        questions = json.load(f)
    for q in questions[:1]:
        chapter = q['chapter']
        quiz_db = db.query(BgQuiz).filter(BgQuiz.chapter == chapter).all()
        qs_db = [qu.question[lang] for qu in quiz_db]
        question = q['question']
        if question in qs_db:
            print(f"Skipping Ch:{chapter} Id:{q['id']}  - {question}")
            continue
        quiz = BgQuiz(
            chapter= q['chapter'],
            difficulty='easy',
            question={lang: q['question']},
            option_a={lang: q['option_a']},
            option_b={lang: q['option_b']},
            option_c={lang: q['option_c']},
            option_d={lang: q['option_d']},
            correct_answer={lang: q['correct_answer']},  # Ensure this is 'a', 'b', 'c', or 'd'
            answer={lang: q['answer']}
        )
        db.add(quiz)
        count += 1
    if count > 0:
        db.commit()
        print(f"Commited {count} questions to DB successfully.")
    else:
        print('No Commits to DB')



    # for c in chapters:
    #     if lang == 'ta':
    #         questions = db.query(QuizQuestionTamil).filter(QuizQuestionTamil.chapter == c).order_by(QuizQuestionTamil.id).all()
    #         data_dict1 = {k: v for k, v in questions[0].__dict__.items() if not k.startswith('_')}
    #         print(data_dict1)
    #         input_file = os.path.join(BASE_DIR, 'static', 'json_files', f'quiz_Ch{c}_{lang}.json')
    #         with open(input_file, "r", encoding="utf-8") as f:
    #             data = json.load(f)
    #         for idx, record in enumerate(questions):
    #             record.question = data[idx]['question']
    #             record.option_a = data[idx]['option_a']
    #             record.option_b = data[idx]['option_b']
    #             record.option_c = data[idx]['option_b']
    #             record.option_d = data[idx]['option_d']
    #             record.correct_answer = data[idx]['correct_answer']
    #             record.answer = data[idx]['answer']
    #         db.commit()
    #         questions2 = db.query(QuizQuestionTamil).filter(QuizQuestionTamil.chapter == c).order_by(QuizQuestionTamil.id).all()
    #         data_dict2 = {k: v for k, v in questions2[0].__dict__.items() if not k.startswith('_')}
    #         print(data_dict2)
    #         print('***************')



def download_public_json(file_id):
    """Downloads a publicly shared file from Google Drive without authentication."""
    print("Downloading JSON from Google Drive...")
    url = f"https://drive.google.com/uc?export=download&id={file_id}"
    response = requests.get(url, timeout=30)
    # response.raise_for_status()
    if response.status_code == 200:
        data = response.json()
        return data
    else:
        raise Exception(f"Failed to download file. Status code: {response.status_code}")

def some_function():
   records = db.query(AcharyaComment).all()
   records_map = {record.id: record for record in records}
   acharyas = ['ramanuja', 'desika', 'madhava', 'sankara']
   lang_code = 'hi'
   for acharya in acharyas:
       json_file = os.path.join(BASE_DIR, "json using codes", f"{acharya}_complete_{lang_code}.json")
       if not os.path.isfile(json_file):
           print (f"The JSON File {acharya}_complete_{lang_code}.json does not exist")
           continue
       with open(json_file, "r", encoding="utf-8") as f:
           json_data = json.load(f)
       exist_ids =[]
       update_ids = []
       for item in json_data:
           idx = item.get('id')
           bhashyam = item.get(f'bhashyam_{lang_code}')
           if not bhashyam:
               print(f'The {acharya}_{lang_code} Bhasham is not available for the id: [{idx}]')
               continue
           record = records_map.get(idx)
           ch = record.chapter_number
           ver = record.verse_number
           acharya_col = getattr(record, acharya)
           if acharya_col.get(lang_code):
               exist_ids.append({idx: f'{ch}-{ver}'})
           else:
               text_bhash = remove_non_printable_from_object(bhashyam)
               acharya_col[lang_code] = f'<b>{ch}-{ver} Translated Sanskrit Content (Gemini):</b>\n{text_bhash}'
               flag_modified(record,acharya)
               update_ids.append({idx: f'{ch}-{ver}'})
       print(f"\nTask Completion Report: {acharya}_{lang_code}")
       print("Exists",len(exist_ids), exist_ids[:5])
       print("Updates", len(update_ids), update_ids[:5])
       if len(update_ids) > 0:
           db.commit()
           print(f'Database commited for {acharya}_{lang_code} updated: {len(update_ids)} records')

if __name__ == '__main__':
    db_path = os.path.join(BASE_DIR, 'gita.db')
    engine = create_engine(f"sqlite:///{db_path}", echo=False)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    metadata = MetaData()
    Base = declarative_base()
    Base.metadata.create_all(bind=engine)

    with SessionLocal() as db:
        try:
            db.query(BgQuiz).delete()
            db.execute(text("DELETE FROM sqlite_sequence WHERE name='bg_quiz';"))
            db.commit()
            # some_function()
            # db_operations()
            # yt_inject_db()
            # export_data()
            # merge_data()
        except Exception as e:
            db.rollback()
            print(f"Error occurred, rolling back: {e}")
            raise e