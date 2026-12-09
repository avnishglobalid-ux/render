
from flask import Flask, jsonify
from datetime import datetime, timezone

app = Flask(__name__)

@app.route("/")
def home():
    return "Render is working! Python Flask server is running."

@app.route("/test")
def test():
    return jsonify({
        "status": "success",
        "message": "Hello from Render!",
        "timestamp": datetime.now(timezone.utc).isoformat()
    })

if __name__ == "__main__":
    import os
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))
