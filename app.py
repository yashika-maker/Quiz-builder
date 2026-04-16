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


# -------------------------------
# HOME PAGE
# -------------------------------
@app.route("/")
def home():
    return render_template("index.html")


# -------------------------------
# CREATE ROOM
# Host enters name first
# Then goes to quiz setup page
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
# Host enters topic, difficulty, etc.
# -------------------------------
@app.route("/quiz_setup")
def quiz_setup():
    room_code = session.get("room")

    if not room_code:
        return redirect(url_for("home"))

    return render_template("quiz_setup.html", room_code=room_code)


# -------------------------------
# GENERATE QUIZ
# Reads quiz settings from quiz_setup.html
# Saves them to Firebase
# -------------------------------
@app.route("/generate_quiz", methods=["POST"])
def generate_quiz():
    room_code = session.get("room")

    if not room_code:
        return redirect(url_for("home"))

    topic = request.form.get("topic")
    difficulty = request.form.get("difficulty")
    num_questions = request.form.get("num_questions")
    answer_mode = request.form.get("answer_mode")
    time_limit = request.form.get("time_limit")

    if not topic or not difficulty or not num_questions:
        return "Missing quiz details"

    # For now this creates sample questions.
    # Later we will replace this with real AI generation.
    quiz_questions = generate_sample_quiz(topic, difficulty, num_questions)

    ref = db.reference(f"rooms/{room_code}")
    ref.update({
        "topic": topic,
        "difficulty": difficulty,
        "num_questions": int(num_questions),
        "answer_mode": answer_mode,
        "time_limit": int(time_limit) if time_limit else None,
        "quiz": quiz_questions,
        "status": "waiting"
    })

    return redirect(url_for("room"))


# -------------------------------
# JOIN ROOM
# Player enters name + room code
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

        return redirect(url_for("room"))
    else:
        return "Room does not exist 😢"


# -------------------------------
# ROOM PAGE
# Shows room code and room details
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

    return render_template(
        "room.html",
        room_code=room_code,
        room=room_data
    )


# -------------------------------
# RUN APP
# -------------------------------
if __name__ == "__main__":
    app.run(debug=True)