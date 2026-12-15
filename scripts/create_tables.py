
from backend.app.database.session import Base, get_engine
import backend.app.database.base

def create_tables():
    print("Creating ProofChain AI database tables...")

    Base.metadata.create_all(bind=get_engine())

    print("All database tables created successfully!")


if __name__ == "__main__":
    create_tables()
