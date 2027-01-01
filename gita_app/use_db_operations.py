import os, json
from sqlalchemy import text
from app import app, db
from models import BgQuiz, GlossaryFaq
from use_and_delete import db_operations

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

def delete_all_records(table):
    # 1. Delete all records
    table_name = table.__tablename__
    print(f"Deleting {table_name} records")
    deleted_count = db.session.query(table).delete()
    # 2. Safely reset auto-increment (only if sqlite_sequence exists)
    seq_exists = db.session.execute(
        text("SELECT name FROM sqlite_master WHERE type='table' AND name='sqlite_sequence';")
    ).fetchone()
    if seq_exists:
        db.session.execute(text(f"DELETE FROM sqlite_sequence WHERE name='{table_name}';"))
    db.session.commit()
    print(f"Successfully deleted {deleted_count} records and reset ID counter.")

def get_table_details():
    lang = 'en'
    data = db.session.query(BgQuiz).where(BgQuiz.chapter == 1, db.func.json_type(BgQuiz.question, f'$.{lang}').is_(None)).order_by(BgQuiz.id).all()
    db_data = [{
        k: v for k, v in q.__dict__.items() if not k.startswith('_')
    } for q in data]
    print(len(data), db_data[:1])

def bg_quiz_operations():
    lang = 'en'
    input_file = os.path.join(BASE_DIR, 'static', 'json_files', f'quiz_en_db.json')
    with open(input_file, "r", encoding="utf-8") as f:
        questions = json.load(f)

    for ch in range(1,19):
        json_list = [q for q in questions if q['chapter'] == ch]
        quiz_db = db.session.query(BgQuiz).filter(BgQuiz.chapter == ch).order_by(BgQuiz.id).all()
        count = 0
        for idx, q in enumerate(json_list):
            quiz_db[idx].question[lang] = q['question']
            quiz_db[idx].option_a[lang] = q['option_a']
            quiz_db[idx].option_b[lang] = q['option_b']
            quiz_db[idx].option_c[lang] = q['option_c']
            quiz_db[idx].option_d[lang] = q['option_d']
            quiz_db[idx].correct_answer[lang] = q['correct_answer']  # Ensure this is 'a', 'b', 'c', or 'd'
            quiz_db[idx].answer[lang] = q['answer']
            count += 1
        if count > 0:
            db.session.commit()
            print(f"Commited {count} questions of Chapter-{ch} to DB successfully.")
        else:
            print(f'No Commits to DB for Chapter-{ch}')


    # for q in questions:
    #     chapter = q['chapter']
    #     quiz_db = db.session.query(BgQuiz).filter(BgQuiz.chapter == chapter).all()
    #     qs_db = [qu.question[lang] for qu in quiz_db]
    #     question = q['question']
    #     if question in qs_db:
    #         print(f"Skipping Ch:{chapter} Id:{q['id']}  - {question}")
    #         continue
    #     quiz = BgQuiz(
    #         chapter=q['chapter'],
    #         difficulty='easy',
    #         question={lang: q['question']},
    #         option_a={lang: q['option_a']},
    #         option_b={lang: q['option_b']},
    #         option_c={lang: q['option_c']},
    #         option_d={lang: q['option_d']},
    #         correct_answer={lang: q['correct_answer']},  # Ensure this is 'a', 'b', 'c', or 'd'
    #         answer={lang: q['answer']}
    #     )
    #     db.session.add(quiz)
    #     count += 1
    # if count > 0:
    #     db.session.commit()
    #     print(f"Commited {count} questions to DB successfully.")
    # else:
    #     print('No Commits to DB')

if __name__ == '__main__':
    # Use the Flask app context instead of create_engine()
    with app.app_context():
        try:
            # get_table_details()
            bg_quiz_operations()
        except Exception as e:
            db.session.rollback()
            print(f"Error occurred, rolling back: {e}")
            raise e
