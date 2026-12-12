from time import perf_counter
from src.llm.gemini_client import GeminiClient


def main():

    llm = GeminiClient()

    print("AUTONOMOUS CODING AGENT")
    print("=" * 50)

    while True:

        prompt = input("\nEnter your problem: ")

        if prompt.lower().strip() == "exit":
            break

        try:
            start = perf_counter()

            response = llm.generate(prompt)

            latency = perf_counter() - start

            print("\nResponse:\n")
            print(response)

            print(f"\nLatency: {latency:.2f} seconds")

        except Exception as error:
            print(f"Error: {error}")


if __name__ == "__main__":
    main()