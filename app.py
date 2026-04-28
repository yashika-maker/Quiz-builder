from flask import Flask, render_template, request, redirect, url_for, session, jsonify
import random
import string
import time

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
# HELPER FUNCTIONS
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
            raise ValueError(
                "Please complete every manual question, all 4 options, and a correct option number from 1 to 4"
            )

        manual_questions.append({
            "question": question_text,
            "options": options,
            "answer": options[int(correct_option) - 1],
            "source": "manual"
        })

    if not manual_questions:
        raise ValueError("Please add at least one manual question or disable the manual question option")

    return manual_questions


def get_question_by_number(quiz_questions, current_question):
    if isinstance(quiz_questions, list):
        question_index = current_question - 1
        if 0 <= question_index < len(quiz_questions):
            return quiz_questions[question_index]
        return None

    if isinstance(quiz_questions, dict):
        question_key = str(current_question - 1)
        return quiz_questions.get(question_key)

    return None


def get_question_responses(room_data, question_index):
    responses = room_data.get("responses", {})

    if isinstance(responses, list):
        if 0 <= question_index < len(responses) and isinstance(responses[question_index], dict):
            return responses[question_index]
        return {}

    if isinstance(responses, dict):
        question_responses = responses.get(str(question_index), {})
        if isinstance(question_responses, dict):
            return question_responses

    return {}


def get_question_results(room_data, question_index):
    results = room_data.get("results", {})

    if isinstance(results, list):
        if 0 <= question_index < len(results) and isinstance(results[question_index], dict):
            return results[question_index]
        return {}

    if isinstance(results, dict):
        question_results = results.get(str(question_index), {})
        if isinstance(question_results, dict):
            return question_results

    return {}


def get_player_count(room_data):
    players = room_data.get("players", {})

    if isinstance(players, dict):
        return len(players)

    return 0


def get_answer_counts(question_responses):
    counts = {
        "A": 0,
        "B": 0,
        "C": 0,
        "D": 0
    }

    for selected_answer in question_responses.values():
        if selected_answer in counts:
            counts[selected_answer] += 1

    return counts


def get_correct_letter(question):
    letters = ["A", "B", "C", "D"]
    answer = str(question.get("answer", "")).strip()

    if answer.upper() in letters:
        return answer.upper()

    for index, option in enumerate(question.get("options", [])):
        if str(option).strip() == answer:
            return letters[index]

    return "A"


def get_player_key_by_name(players, player_name):
    if not isinstance(players, dict):
        return None

    for player_key, player_data in players.items():
        if player_data.get("name") == player_name:
            return player_key

    return None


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

    if room_data.get("status") in ["starting", "playing"]:
        return redirect(url_for("quiz"))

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
# QUIZ PAGE
# -------------------------------
@app.route("/quiz")
def quiz():
    room_code = session.get("room")

    if not room_code:
        return redirect(url_for("home"))

    ref = db.reference(f"rooms/{room_code}")
    room_data = ref.get()

    if not room_data:
        return redirect(url_for("home"))

    if room_data.get("status") == "starting":
        return render_template(
            "quiz.html",
            room_code=room_code,
            is_starting=True,
            countdown_seconds=5,
            topic=room_data.get("topic", "Quiz")
        )

    if room_data.get("status") != "playing":
        return redirect(url_for("room"))

    current_question = int(room_data.get("current_question", 1))
    quiz_questions = room_data.get("quiz", [])
    question = get_question_by_number(quiz_questions, current_question)

    if not question:
        return "Question not found"

    question_index = current_question - 1
    question_responses = get_question_responses(room_data, question_index)
    answer_counts = get_answer_counts(question_responses)
    question_results = get_question_results(room_data, question_index)

    player_name = session.get("player_name")
    locked_answer = question_responses.get(player_name) if player_name else None
    answered_players = sorted(question_responses.keys())
    total_players = get_player_count(room_data)

    time_limit = room_data.get("time_limit")
    time_remaining = None

    if time_limit:
        question_started_at = room_data.get("question_started_at")
        if question_started_at:
            elapsed_seconds = int(time.time()) - int(question_started_at)
            time_remaining = max(0, int(time_limit) - elapsed_seconds)
        else:
            time_remaining = int(time_limit)

    is_host = session.get("is_host", False)
    from_result = request.args.get("from_result") == "1"

    if not is_host and question_results and not from_result:
        return redirect(url_for("result_page", question_index=question_index))

    is_waiting_next = (not is_host) and bool(question_results) and from_result

    return render_template(
        "quiz.html",
        room_code=room_code,
        is_starting=False,
        current_question=current_question,
        question_index=question_index,
        total_questions=room_data.get("num_questions", len(quiz_questions)),
        topic=room_data.get("topic", "Quiz"),
        question=question,
        time_limit=time_limit if not is_waiting_next else None,
        time_remaining=time_remaining if not is_waiting_next else None,
        answer_reveal_mode=room_data.get("answer_reveal_mode"),
        locked_answer=locked_answer,
        answered_count=len(question_responses),
        total_players=total_players,
        answered_players=answered_players,
        answer_counts=answer_counts,
        chart_total=max(1, len(question_responses)),
        question_results=question_results,
        is_question_ended=bool(question_results),
        correct_letter=get_correct_letter(question),
        player_name=player_name,
        is_waiting_next=is_waiting_next,
        is_host=is_host
    )


# -------------------------------
# RESULT PAGE
# -------------------------------
@app.route("/result")
def result_page():
    room_code = session.get("room")
    player_name = session.get("player_name")

    if not room_code or not player_name:
        return redirect(url_for("home"))

    room_data = db.reference(f"rooms/{room_code}").get()

    if not room_data:
        return redirect(url_for("home"))

    question_index = int(request.args.get("question_index", int(room_data.get("current_question", 1)) - 1))
    question_results = get_question_results(room_data, question_index)

    if not question_results:
        return redirect(url_for("quiz"))

    player_result = question_results.get(player_name)
    quiz_questions = room_data.get("quiz", [])
    question = get_question_by_number(quiz_questions, question_index + 1)

    return render_template(
        "result.html",
        room_code=room_code,
        topic=room_data.get("topic", "Quiz"),
        current_question=question_index + 1,
        total_questions=room_data.get("num_questions", len(quiz_questions)),
        player_name=player_name,
        player_result=player_result,
        correct_letter=get_correct_letter(question) if question else "A",
        correct_answer=question.get("answer") if question else "",
        countdown_seconds=8
    )


# -------------------------------
# LIVE ANSWER STATUS FOR HOST
# -------------------------------
@app.route("/answer_status")
def answer_status():
    if not session.get("is_host"):
        return jsonify({"success": False, "message": "Only the host can view answer status."}), 403

    room_code = request.args.get("room_code") or session.get("room")

    if not room_code:
        return jsonify({"success": False, "message": "Room not found."}), 404

    ref = db.reference(f"rooms/{room_code}")
    room_data = ref.get()

    if not room_data:
        return jsonify({"success": False, "message": "Room not found."}), 404

    requested_question_index = request.args.get("question_index")

    if requested_question_index is not None:
        question_index = int(requested_question_index)
    else:
        current_question = int(room_data.get("current_question", 1))
        question_index = current_question - 1

    question_responses = get_question_responses(room_data, question_index)
    answered_players = sorted(question_responses.keys())
    total_players = get_player_count(room_data)
    answer_counts = get_answer_counts(question_responses)

    quiz_questions = room_data.get("quiz", [])
    question = get_question_by_number(quiz_questions, question_index + 1)
    question_results = get_question_results(room_data, question_index)
    correct_letter = get_correct_letter(question) if question else "A"

    correct_count = 0
    for result in question_results.values():
        if isinstance(result, dict) and result.get("correct"):
            correct_count += 1

    return jsonify({
        "success": True,
        "answered_count": len(question_responses),
        "total_players": total_players,
        "answered_players": answered_players,
        "counts": answer_counts,
        "is_ended": bool(question_results),
        "correct_letter": correct_letter,
        "correct_answer": question.get("answer") if question else "",
        "correct_count": correct_count
    })


# -------------------------------
# END QUESTION AND UPDATE SCORES
# -------------------------------
@app.route("/end_question", methods=["POST"])
def end_question():
    if not session.get("is_host"):
        return jsonify({"success": False, "message": "Only the host can end the question."}), 403

    room_code = request.form.get("room_code") or session.get("room")

    if not room_code:
        return jsonify({"success": False, "message": "Room not found."}), 404

    room_ref = db.reference(f"rooms/{room_code}")
    room_data = room_ref.get()

    if not room_data:
        return jsonify({"success": False, "message": "Room not found."}), 404

    question_index = int(request.form.get("question_index", int(room_data.get("current_question", 1)) - 1))
    existing_results = get_question_results(room_data, question_index)

    if existing_results:
        correct_count = sum(
            1 for result in existing_results.values()
            if isinstance(result, dict) and result.get("correct")
        )
        quiz_questions = room_data.get("quiz", [])
        question = get_question_by_number(quiz_questions, question_index + 1)

        return jsonify({
            "success": True,
            "already_checked": True,
            "results": existing_results,
            "correct_count": correct_count,
            "correct_letter": get_correct_letter(question) if question else "A",
            "correct_answer": question.get("answer") if question else ""
        })

    quiz_questions = room_data.get("quiz", [])
    question = get_question_by_number(quiz_questions, question_index + 1)

    if not question:
        return jsonify({"success": False, "message": "Question not found."}), 404

    correct_letter = get_correct_letter(question)
    question_responses = get_question_responses(room_data, question_index)
    players = room_data.get("players", {})
    results = {}
    correct_count = 0

    for player_name, selected_answer in question_responses.items():
        is_correct = selected_answer == correct_letter
        points = 1 if is_correct else 0

        results[player_name] = {
            "selected": selected_answer,
            "correct": is_correct,
            "points": points
        }

        if is_correct:
            correct_count += 1
            player_key = get_player_key_by_name(players, player_name)

            if player_key:
                current_score = int(players[player_key].get("score", 0))
                room_ref.child("players").child(player_key).child("score").set(current_score + points)

    room_ref.child("results").child(str(question_index)).set(results)

    return jsonify({
        "success": True,
        "already_checked": False,
        "results": results,
        "correct_letter": correct_letter,
        "correct_answer": question.get("answer"),
        "correct_count": correct_count,
        "answered_count": len(question_responses)
    })


# -------------------------------
# STUDENT QUESTION RESULT
# -------------------------------
@app.route("/question_result_status")
def question_result_status():
    room_code = request.args.get("room_code") or session.get("room")
    player_name = request.args.get("player_name") or session.get("player_name")

    if not room_code or not player_name:
        return jsonify({"success": False, "message": "Player session not found."}), 401

    room_data = db.reference(f"rooms/{room_code}").get()

    if not room_data:
        return jsonify({"success": False, "message": "Room not found."}), 404

    question_index = int(request.args.get("question_index", int(room_data.get("current_question", 1)) - 1))
    question_results = get_question_results(room_data, question_index)
    player_result = question_results.get(player_name)

    quiz_questions = room_data.get("quiz", [])
    question = get_question_by_number(quiz_questions, question_index + 1)

    return jsonify({
        "success": True,
        "is_ended": bool(question_results),
        "result": player_result,
        "correct_letter": get_correct_letter(question) if question else "A",
        "correct_answer": question.get("answer") if question else ""
    })


# -------------------------------
# SUBMIT ANSWER
# -------------------------------
@app.route("/submit_answer", methods=["POST"])
def submit_answer():
    wants_json = request.headers.get("X-Requested-With") == "XMLHttpRequest"

    room_code = request.form.get("room_code") or session.get("room")
    player_name = request.form.get("player_name") or session.get("player_name")

    if not room_code or not player_name:
        if wants_json:
            return jsonify({
                "success": False,
                "message": "Player session not found."
            }), 401
        return redirect(url_for("home"))

    room_code = room_code.upper()

    selected_answer = request.form.get("selected_answer")
    question_index = request.form.get("question_index")

    if selected_answer not in ["A", "B", "C", "D"] or question_index is None:
        if wants_json:
            return jsonify({
                "success": False,
                "message": "Please choose an answer."
            }), 400
        return redirect(url_for("quiz"))

    room_ref = db.reference(f"rooms/{room_code}")
    room_data = room_ref.get()

    if not room_data or room_data.get("status") != "playing":
        if wants_json:
            return jsonify({
                "success": False,
                "message": "Quiz is not accepting answers right now."
            }), 400
        return redirect(url_for("room"))

    current_question_index = int(room_data.get("current_question", 1)) - 1

    if int(question_index) != current_question_index:
        if wants_json:
            return jsonify({
                "success": False,
                "message": "This question is no longer active."
            }), 409
        return redirect(url_for("quiz"))

    response_ref = room_ref.child("responses").child(str(question_index)).child(player_name)
    existing_answer = response_ref.get()

    if existing_answer is None:
        response_ref.set(selected_answer)

    if wants_json:
        return jsonify({
            "success": True,
            "message": "Answer locked.",
            "selected_answer": selected_answer,
            "room_code": room_code,
            "question_index": question_index,
            "player_name": player_name
        })

    return redirect(url_for("quiz"))


# -------------------------------
# START GAME
# -------------------------------
@app.route("/start_game/<room_code>", methods=["POST"])
def start_game(room_code):
    if not session.get("is_host"):
        return redirect(url_for("home"))

    ref = db.reference(f"rooms/{room_code}")
    ref.update({
        "status": "starting",
        "current_question": 1
    })

    return redirect(url_for("quiz"))


# -------------------------------
# BEGIN QUIZ AFTER COUNTDOWN
# -------------------------------
@app.route("/begin_quiz", methods=["POST"])
def begin_quiz():
    room_code = session.get("room")

    if not room_code:
        return redirect(url_for("home"))

    ref = db.reference(f"rooms/{room_code}")
    room_data = ref.get()

    if not room_data:
        return redirect(url_for("home"))

    if room_data.get("status") == "starting":
        ref.update({
            "status": "playing",
            "question_started_at": int(time.time())
        })

    return redirect(url_for("quiz"))


# -------------------------------
# RUN APP
# -------------------------------
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5050, debug=True)








