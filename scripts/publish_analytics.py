"""Executa a publicação do staging para analytics."""

from radar.database import connect
from radar.publishing import publish_staged_runs


def main():
    print("=" * 70)
    print("PUBLICAÇÃO ANALYTICS - RADAR MACROECONÔMICO")
    print("=" * 70)

    with connect() as conn:
        result = publish_staged_runs(conn)

    print("\nResultado:")
    for key, value in result.items():
        print(f"  {key:<12} {value:>10,}")

    print("\nPublicação finalizada.")


if __name__ == "__main__":
    main()
