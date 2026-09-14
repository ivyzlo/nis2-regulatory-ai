import json
import requests
from pathlib import Path

from deepeval.test_case import LLMTestCase
from deepeval.metrics import AnswerRelevancyMetric
from deepeval.models import DeepEvalBaseLLM



# paths

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
RESULTS_DIR = BASE_DIR / "results"
RESULTS_DIR.mkdir(exist_ok=True)

with open(DATA_DIR / "context.txt", "r", encoding="utf-8") as f:
    context = f.read()

with open(DATA_DIR / "dataset.json", "r", encoding="utf-8") as f:
    dataset = json.load(f)




class OllamaLLM(DeepEvalBaseLLM):
    def __init__(self, model_name="mistral"):
        self.model_name = model_name
        self.load_model()

    def load_model(self):
        pass

    def generate(self, prompt: str) -> str:
        response = requests.post(
            "http://localhost:11434/api/chat",
            json={
                "model": self.model_name,
                "messages": [{"role": "user", "content": prompt}],
                "stream": False
            },
            timeout=600
        )
        response.raise_for_status()
        return response.json()["message"]["content"]

    async def a_generate(self, prompt: str) -> str:
        return self.generate(prompt)

    def get_model_name(self) -> str:
        return f"ollama-{self.model_name}"



ollama_llm = OllamaLLM()

metric = AnswerRelevancyMetric(
    model=ollama_llm,
    threshold=0.5
)



results = []

for item in dataset:
    prompt = f"""
{context}

User question:
{item['question']}
"""
    model_answer = ollama_llm.generate(prompt)

    test_case = LLMTestCase(
        input=item["question"],
        actual_output=model_answer,
        expected_output=item["expected_answer"]
    )

    score = metric.measure(test_case)

    results.append({
        "id": item["id"],
        "country": item["country"],
        "question": item["question"],
        "expected_answer": item["expected_answer"],
        "model_answer": model_answer,
        "deepeval_score": score,
        "human_score": None
    })

    print(f"Q{item['id']} ({item['country']}) → DeepEval score: {score:.2f}")



with open(RESULTS_DIR / "results.json", "w", encoding="utf-8") as f:
    json.dump(results, f, indent=2, ensure_ascii=False)

print("\n Evaluation complete.")
print("Results saved to results/results.json")
