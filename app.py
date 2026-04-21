from flask import Flask, render_template, request, redirect, url_for, session
import random
import string

# Firebase imports
import firebase_admin
from firebase_admin import credentials, db

# -------------------------------
# FIREBASE SETUP
# -------------------------------
cred = credentials.Certificate("firebase_key.json")
firebase_admin.initialize_app(cred, {
    "databaseURL": "https://quiz-builder-26e4c-default-rtdb.asia-southeast1.firebasedatabase.app/"
})

app = Flask(__name__)
app.secret_key = "quiz_secret_key"


# -------------------------------
# HELPER FUNCTION
# -------------------------------
def generate_room_code(length=5):
    return ''.join(random.choices(string.ascii_uppercase, k=length))


def generate_sample_quiz(topic, difficulty, num_questions):
    quiz = []

    for i in range(1, int(num_questions) + 1):
        quiz.append({
            "question": f"{difficulty.title()} question {i} on {topic}?",
            "options": [
                f"{topic} Option A",
                f"{topic} Option B",
                f"{topic} Option C",
                f"{topic} Option D"
            ],
            "answer": f"{topic} Option A"
        })

    return quiz


def collect_manual_questions(form):
    if form.get("manual_questions_enabled") != "true":
        return []

    questions = form.getlist("manual_question[]")
    option_1_values = form.getlist("manual_option_1[]")
    option_2_values = form.getlist("manual_option_2[]")
    option_3_values = form.getlist("manual_option_3[]")
    option_4_values = form.getlist("manual_option_4[]")
    correct_options = form.getlist("manual_correct_option[]")

    manual_questions = []

    for index, question in enumerate(questions):
        options = [
            option_1_values[index].strip() if index < len(option_1_values) else "",
            option_2_values[index].strip() if index < len(option_2_values) else "",
            option_3_values[index].strip() if index < len(option_3_values) else "",
            option_4_values[index].strip() if index < len(option_4_values) else ""
        ]
        correct_option = correct_options[index].strip() if index < len(correct_options) else ""
        question_text = question.strip()

        if not question_text and not any(options) and not correct_option:
            continue

        if not question_text or not all(options) or correct_option not in ["1", "2", "3", "4"]:
            raise ValueError("Please complete every manual question, all 4 options, and a correct option number from 1 to 4")

        manual_questions.append({
            "question": question_text,
            "options": options,
            "answer": options[int(correct_option) - 1],
            "source": "manual"
        })

    if not manual_questions:
        raise ValueError("Please add at least one manual question or disable the manual question option")

    return manual_questions


# -------------------------------
# HOME PAGE
# -------------------------------
@app.route("/")
def home():
    return render_template("index.html")


# -------------------------------
# CREATE ROOM
# -------------------------------
@app.route("/create_room", methods=["POST"])
def create_room():
    player_name = request.form.get("player_name")

    if not player_name:
        return "Please enter your name"

    room_code = generate_room_code()

    ref = db.reference(f"rooms/{room_code}")
    ref.set({
        "host": player_name,
        "players": {},
        "status": "setup"
    })

    session["room"] = room_code
    session["player_name"] = player_name
    session["is_host"] = True

    return redirect(url_for("quiz_setup"))


# -------------------------------
# QUIZ SETUP PAGE
# -------------------------------
@app.route("/quiz_setup")
def quiz_setup():
    room_code = session.get("room")

    if not room_code:
        return redirect(url_for("home"))

    return render_template("quiz_setup.html", room_code=room_code)


# -------------------------------
# SETUP QUIZ
# -------------------------------
@app.route("/setup_quiz", methods=["POST"])
def setup_quiz():
    room_code = session.get("room")

    if not room_code:
        return redirect(url_for("home"))

    topic = request.form.get("topic")
    difficulty = request.form.get("difficulty")
    num_questions = request.form.get("num_questions")
    answer_reveal_mode = request.form.get("answer_reveal_mode")
    time_limit = request.form.get("time_limit")

    if not topic or not difficulty or not num_questions:
        return "Missing quiz details"

    try:
        generated_questions = generate_sample_quiz(topic, difficulty, num_questions)
        manual_questions = collect_manual_questions(request.form)
    except ValueError as error:
        return str(error)

    quiz_questions = generated_questions + manual_questions

    ref = db.reference(f"rooms/{room_code}")
    ref.update({
        "topic": topic,
        "difficulty": difficulty,
        "generated_questions": int(num_questions),
        "manual_questions_count": len(manual_questions),
        "num_questions": len(quiz_questions),
        "answer_reveal_mode": answer_reveal_mode,
        "time_limit": int(time_limit) if time_limit else None,
        "quiz": quiz_questions,
        "status": "waiting"
    })

    return redirect(url_for("room"))


# -------------------------------
# JOIN ROOM
# -------------------------------
@app.route("/join_room", methods=["POST"])
def join_room():
    room_code = request.form.get("room_code")
    player_name = request.form.get("player_name")

    if not room_code:
        return "Please enter a room code"

    if not player_name:
        return "Please enter your name"

    room_code = room_code.upper()

    ref = db.reference(f"rooms/{room_code}")
    room = ref.get()

    if room:
        ref.child("players").push({
            "name": player_name,
            "score": 0
        })

        session["room"] = room_code
        session["player_name"] = player_name
        session["is_host"] = False
        session["has_character"] = False

        return redirect(url_for("room"))
    else:
        return "Room does not exist"


# -------------------------------
# SELECT CHARACTER
# -------------------------------
@app.route("/select_character", methods=["POST"])
def select_character():
    room_code = session.get("room")
    player_name = session.get("player_name")
    character = request.form.get("character")

    if not room_code or not player_name or not character:
        return redirect(url_for("home"))

    ref = db.reference(f"rooms/{room_code}/players")
    players = ref.get()

    if players:
        for key, value in players.items():
            if value.get("name") == player_name:
                ref.child(key).update({"character": character})
                break

    session["has_character"] = True

    return redirect(url_for("room"))


# -------------------------------
# ROOM PAGE
# -------------------------------
@app.route("/room")
def room():
    room_code = session.get("room")

    if not room_code:
        return redirect(url_for("home"))

    ref = db.reference(f"rooms/{room_code}")
    room_data = ref.get()

    if not room_data:
        return redirect(url_for("home"))

    is_host = session.get("is_host", False)
    has_character = session.get("has_character", False)

    return render_template(
        "room.html",
        room_code=room_code,
        room=room_data,
        is_host=is_host,
        has_character=has_character
    )


# -------------------------------
# START GAME
# -------------------------------
@app.route("/start_game/<room_code>", methods=["POST"])
def start_game(room_code):
    if not session.get("is_host"):
        return redirect(url_for("home"))

    ref = db.reference(f"rooms/{room_code}")
    ref.update({"status": "playing"})

    return redirect(url_for("room"))


# -------------------------------
# RUN APP
# -------------------------------
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5050, debug=True)

