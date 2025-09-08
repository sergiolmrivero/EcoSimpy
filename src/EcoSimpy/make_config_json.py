import os
import json

from altair import Description

def get_abs_path(*parts):
    return os.path.abspath(os.path.join(*parts))

def get_path_connector():
    """
    Returns the appropriate path connector based on the operating system.
    "/" for Linux/Mac, "\\" for Windows.
    """
    return "\\" if os.name == "nt" else "/"


def make_config_json(target_dir):
    """
    Generate a config.json file in the given directory if it exists.
    :param target_dir: Directory where config.json will be generated
    """
    base_dir = os.path.abspath(target_dir)
    if not os.path.isdir(base_dir):
        print(f"Directory does not exist: {base_dir}")
        return False
    path_connector = get_path_connector()

    config = {
        "Description": "Configuration file for EcoSimpy simulation",
        "Version": "0.0.1",
        "License": "GPL-3.0",
        "paths":{
            "app": base_dir,
            "models": get_abs_path(base_dir, "models") + path_connector,
            "scenarios": get_abs_path(base_dir, "scenarios") + path_connector,
            "runs": get_abs_path(base_dir, "runs") + path_connector,
            "results": get_abs_path(base_dir, "results") + path_connector,
            "analisys": get_abs_path(base_dir, "analisys") + path_connector
        },
        "files": {
            "model": get_abs_path(base_dir, "models") + path_connector + "model.json",
            "scenarios": get_abs_path(base_dir, "scenarios") + path_connector + "scenarios.json"
        }
    }


    config_path = get_abs_path(base_dir, "config.json")
    with open(config_path, "w") as f:
        json.dump(config, f, indent=4)

    print(f"config.json generated successfully at {config_path}")
    return True



def generate_config_file():
    """Generate the config.json file in the current directory
    """
    current_dir = os.getcwd()
    make_config_json(current_dir)
    print(f"Generated config.json file at {current_dir}/config.json")