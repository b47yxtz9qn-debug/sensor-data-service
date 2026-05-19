from dotenv import load_dotenv
load_dotenv()

import os
from app.application import ReceiveSensorDataApp

host = os.getenv("HOST", "0.0.0.0")
port = int(os.getenv("PORT", "8000"))
debug = os.getenv("DEBUG", "").lower() == "true"

app_instance = ReceiveSensorDataApp(name="ReceiveSensorData", domain=host, port=port)
app = app_instance.app

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=host, port=port, reload=debug)
