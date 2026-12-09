import config
from flask import Flask, render_template, request, redirect, url_for, abort
import sqlite3
from werkzeug.security import generate_password_hash, check_password_hash
from flask_login import LoginManager,UserMixin, login_user, logout_user, current_user, login_required

app = Flask(__name__)
app.config["SECRET_KEY"] = config.secret_key

login_manager = LoginManager(app)
login_manager.login_view = "login"

connection = sqlite3.connect("SQLite.db", check_same_thread=False)
cursor = connection.cursor()

class User(UserMixin):
    def __init__(self, id, username, password_hash, email):
        self.id = id
        self.username = username
        self.password_hash = password_hash
        self.email = email

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

@login_manager.user_loader
def load_user(user_id):
    user = cursor.execute("SELECT * FROM user WHERE id = ?", (user_id,)).fetchone()
    if user is not None:
        return User(user[0], user[1], user[2], user[3])
    return None

def close_db(connection=None):
    if connection is not None:
        connection.close()

@app.teardown_appcontext
def close_connetion(exception):
    close_db()

@app.route("/")
def index():
    cursor.execute('''SELECT post.id, post.title, post.content, post.author_id, user.username,
                       COUNT(like.id) AS likes FROM post
                       JOIN user ON post.author_id = user.id
                       LEFT JOIN like ON post.id = like.post_id
                       GROUP BY post.id, post.title, post.content, post.author_id, user.username''')
    results = cursor.fetchall()
    posts = []
    for post in reversed(results):
        posts.append(
            {"id": post[0], "title": post[1], "content": post[2], "author_id": post[3], "username": post[4],
             "likes": post[5]}
        )
        if current_user.is_authenticated:
            cursor.execute(
                "SELECT post_id FROM like where user_id = ?", (current_user.id,)
            )
            likes_result = cursor.fetchall()
            liked_posts = []
            for like in likes_result:
                liked_posts.append(like[0])
            posts[-1]["liked_posts"] = liked_posts
    context = {"posts": posts}
    return render_template("index.html", **context)

@app.route("/post/<int:post_id>")
def post(post_id):
    result = cursor.execute("SELECT * FROM post WHERE id = ?", (post_id,)).fetchone()
    if result is None:
        abort(404)
    post_dict = {"id": result[0], "title": result[1], "content": result[2], "author_id": result[3]}
    comment_rows = cursor.execute(
        """SELECT comment.comment, user.username FROM comment
           JOIN user ON comment.user_id = user.id
           WHERE comment.post_id = ?""",
        (post_id,)
    ).fetchall()
    comments = []
    for row in reversed(comment_rows):
        comments.append({"comment": row[0], "author": row[1]})
    return render_template("post.html", post=post_dict, comments=comments)

@app.route("/post/add", methods=["GET", "POST"])
@login_required
def add_post():
    if request.method == "POST":
        title = request.form["title"]
        content = request.form["content"]
        cursor.execute(
            "INSERT INTO post (title, content, author_id) VALUES (?, ?, ?)",
            (title, content, current_user.id)
        )
        connection.commit()
        return redirect(url_for("index"))
    return render_template("add_post.html")

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]
        email = request.form["email"]
        try:
            cursor.execute(
            "INSERT INTO user (username, password_hash, email) VALUES (?, ?, ?)",
                (username, generate_password_hash(password), email)

            )
            connection.commit()
            print("Regestrierung war erfolgreich")
            return render_template("login.html")
        except sqlite3.IntegrityError:
            print("Diesen Nutzernamen gibt es schon")
            return render_template("register.html", message="Diesen Nutzernamen gibt es schon")
    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        password = request.form["password"]
        identifier = request.form["usernameoremail"]
        user = cursor.execute(
            "SELECT * FROM user WHERE username = ? OR email = ?",
            (identifier, identifier)
        ).fetchone()
        if user:
            user_obj = User(user[0], user[1], user[2], user[3])
            if user_obj.check_password(password):
                login_user(user_obj)
                return redirect(url_for("index"))
        return render_template("login.html", message="Nutzername/E-Mail oder Passwort falsch")
    return render_template("login.html")

@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("index"))

@app.route("/post/delete/<int:post_id>", methods=["GET", "POST"])
@login_required
def delete_post(post_id):
    post = cursor.execute("SELECT * FROM post WHERE id = ?",
                          (post_id,)).fetchone()
    if post and post[3] == current_user.id:
        cursor.execute("DELETE FROM post WHERE id = ?", (post_id,))
        connection.commit()
        return redirect(url_for("index"))
    return redirect(url_for("index"))

def user_is_liking(user_id, post_id):
    like = cursor.execute(
        "SELECT * FROM like WHERE user_id = ? AND post_id = ?",
        (user_id, post_id)
    ).fetchone()
    return bool(like)

@app.route("/like/<int:post_id>", methods=["GET", "POST"])
@login_required
def like_post(post_id):
    post = cursor.execute("SELECT * FROM post WHERE id = ?",
                          (post_id,)).fetchone()
    if post:
        if user_is_liking(current_user.id, post_id):
            cursor.execute("DELETE FROM like WHERE user_id = ? AND post_id = ?",
                           (current_user.id, post_id))
            connection.commit()
            print("Ein Like wurde entfernt")
        else:
            cursor.execute("INSERT INTO like (user_id, post_id) VALUES (?, ?)",
                           (current_user.id, post_id))
            connection.commit()
            print("Ein Like wurde hinzugefügt")
        return redirect(url_for("index"))

@app.route("/post/edit/<int:post_id>", methods=["GET", "POST"])
@login_required
def edit_post(post_id):
    result = cursor.execute("SELECT * FROM post WHERE id = ?", (post_id,)).fetchone()
    if result is None or result[3] != current_user.id:
        return redirect(url_for("index"))

    if request.method == "POST":
        title = request.form["title"]
        content = request.form["content"]
        cursor.execute(
            "UPDATE post SET title = ?, content = ? WHERE id = ?",
            (title, content, post_id)
        )
        connection.commit()
        return redirect(url_for("post", post_id=post_id))

    post_dict = {"id": result[0], "title": result[1], "content": result[2]}
    return render_template("edit_post.html", post=post_dict)

@app.route("/comment/<int:post_id>", methods=["GET", "POST"])
@login_required
def comment_post(post_id):
    if request.method == "POST":
        comment = request.form["comment"]
        cursor.execute("INSERT INTO comment (user_id, post_id, comment) VALUES (?, ?, ?)",
                       (current_user.id, post_id, comment))
        connection.commit()
        return redirect(url_for("post", post_id=post_id))
    return render_template("add_comment.html")

if __name__ == "__main__":
    app.run()