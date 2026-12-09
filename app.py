
from flask import Flask

app = Flask(__name__)


@app.route("/")
def home():
    return """
    <!DOCTYPE html>
    <html>
    <head>
        <title>Avenza - Coaching Management</title>
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <style>
            body {
                margin: 0;
                font-family: Arial, sans-serif;
                background: #f4f6fb;
                color: #172033;
            }
            header {
                background: #172554;
                color: white;
                padding: 24px;
            }
            header h1 {
                margin: 0;
                font-size: 28px;
            }
            header p {
                color: #c7d2fe;
            }
            main {
                padding: 20px;
            }
            .card {
                background: white;
                padding: 22px;
                margin: 14px 0;
                border-radius: 14px;
                box-shadow: 0 3px 12px #0000000d;
            }
            .number {
                font-size: 30px;
                font-weight: bold;
                color: #4f46e5;
            }
            footer {
                text-align: center;
                padding: 25px;
                color: #64748b;
            }
        </style>
    </head>
    <body>
        <header>
            <h1>Avenza</h1>
            <p>Smart Coaching Centre Management</p>
        </header>
        <main>
            <h2>Dashboard</h2>
            <div class="card">
                <p>Total Students</p>
                <div class="number">0</div>
            </div>
            <div class="card">
                <p>Active Courses</p>
                <div class="number">0</div>
            </div>
            <div class="card">
                <p>Today's Attendance</p>
                <div class="number">0</div>
            </div>
            <div class="card">
                <p>Fees Collected</p>
                <div class="number">₹0</div>
            </div>
        </main>
        <footer>Powered by Avenza</footer>
    </body>
    </html>
    """


@app.route("/health")
def health():
    return {"status": "ok", "app": "Avenza"}


if __name__ == "__main__":
    app.run()
  
