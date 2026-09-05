class RunStatistics:

    @staticmethod
    def calculate(results: list[dict]) -> dict:
        total = len(results)

        success = sum(
            1
            for result in results
            if result.get("success") is True
        )

        failed = total - success

        success_rate = (
            (success / total) * 100
            if total > 0
            else 0
        )

        total_duration = sum(
            result.get("duration", 0)
            for result in results
        )

        average_duration = (
            total_duration / total
            if total > 0
            else 0
        )

        return {
            "total": total,
            "success": success,
            "failed": failed,
            "success_rate": round(success_rate, 2),
            "total_duration": round(total_duration, 3),
            "average_duration": round(average_duration, 3),
        }