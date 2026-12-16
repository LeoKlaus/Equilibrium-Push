from fastapi import FastAPI


def create_app() -> FastAPI:
    app = FastAPI(title="Equilibrium Push Relay")

    @app.get("/health")
    def health() -> dict:
        return {"ok": True}

    return app
