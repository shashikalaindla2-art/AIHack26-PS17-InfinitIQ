from src.generate_data import generate_dataset
from src.train_evaluate import run_training_and_eval

if __name__ == "__main__":
    generate_dataset(n_samples=600)
    run_training_and_eval()
