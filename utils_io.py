import pathlib
from pathlib import Path
from typing import Callable, Any

def ensure_outdir_and_write(path: str | Path, write_fn: Callable[[Path, Any], None], *args, **kwargs) -> None:
    """
    Ensures the parent directory of 'path' exists, then calls 'write_fn(path, *args, **kwargs)'.
    
    Args:
        path: The full path to the file to be written.
        write_fn: A function that takes the Path object as its first argument, 
                  followed by *args and **kwargs.
                  Example: pd.DataFrame.to_csv, Path.write_text, etc.
        *args: Positional arguments for write_fn.
        **kwargs: Keyword arguments for write_fn.
    """
    p = Path(path)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        write_fn(p, *args, **kwargs)
    except Exception as e:
        # Re-raise exception after logging or handling if necessary. 
        # For now, we just let it bubble up, but the mkdir part is the critical fix.
        raise e
