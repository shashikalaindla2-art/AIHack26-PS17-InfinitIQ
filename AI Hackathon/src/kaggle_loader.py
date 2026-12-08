import os
import pandas as pd


def load_civic_dataset(fallback_csv_path: str) -> tuple[pd.DataFrame, str]:
    """
    Load grievance/civic dataset via kagglehub KaggleDatasetAdapter.PANDAS when configured,
    falling back seamlessly to the local CSV so training/routing always works offline or on Vercel.
    Reference: https://github.com/Kaggle/kagglehub/blob/main/README.md#kaggledatasetadapterpandas
    """
    handle = (os.environ.get("KAGGLE_DATASET_HANDLE") or "").strip()
    file_path = (os.environ.get("KAGGLE_DATASET_FILE") or "").strip() or None

    if handle:
        try:
            import kagglehub
            from kagglehub import KaggleDatasetAdapter

            df = kagglehub.dataset_load(
                KaggleDatasetAdapter.PANDAS,
                handle,
                file_path,
            )
            if isinstance(df, dict):
                df = next(iter(df.values()))
            if isinstance(df, pd.DataFrame) and len(df) > 0:
                required = {"complaint_id", "ward", "complaint_text", "department", "sub_category", "urgency_score"}
                if required.issubset(set(df.columns)):
                    return df, f"kagglehub ({handle})"
        except Exception:
            pass

    return pd.read_csv(fallback_csv_path), f"local_csv ({os.path.basename(fallback_csv_path)})"
