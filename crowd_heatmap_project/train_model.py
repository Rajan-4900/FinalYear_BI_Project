import pandas as pd
from sklearn.tree import DecisionTreeClassifier
import pickle
from pathlib import Path

# Paths next to this script, so `python run.py train` works from the project root.
HERE = Path(__file__).resolve().parent

# load dataset
df = pd.read_csv(HERE / "business_dataset.csv")

X = df[["crowd","shops","area"]]
y = df["business"]

# convert text to numbers
X = pd.get_dummies(X)

model = DecisionTreeClassifier(random_state=0)
model.fit(X, y)

# save model
with open(HERE / "business_model.pkl", "wb") as f:
    pickle.dump(model, f)

print("Model trained successfully")
