"""Конфигурация параметров для обработки данных ТДСК."""
from pathlib import Path
from dataclasses import dataclass

@dataclass
class Config:
    root: Path = None
    out_dir: Path = None
    old_data_dir: Path = None
    new_data_dir: Path = None
    compare_dir: Path = None

    scraper_url: str = 'https://www.t-dsk.ru/buildings/search-apartments/'
    scraper_max_pages: int = 400
    scraper_timeout: int = 30
    scraper_sleep_min: float = 0.5
    scraper_sleep_max: float = 1.2
    scraper_user_agent: str = (
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
        'AppleWebKit/537.36 (KHTML, like Gecko) '
        'Chrome/124.0.0.0 Safari/537.36'
    )

    retry_total: int = 3
    retry_backoff_factor: float = 0.6
    retry_status_forcelist: list = None

    area_bins: list = None
    area_labels: list = None

    price_bins: list = None
    price_labels: list = None

    output_daily_by_building_wide: str = 'daily_by_building'
    output_daily_by_building_long: str = 'daily_by_building_long'
    output_monthly_by_room: str = 'monthly_by_room_count'
    output_new_sample: str = 'tdsk_new_sample'
    output_comparison_prefix: str = 'comparison'

    def __post_init__(self):
        if self.root is None:
            self.root = Path(__file__).resolve().parents[1]

        if self.out_dir is None:
            self.out_dir = self.root / 'outputs'
        if self.old_data_dir is None:
            self.old_data_dir = self.out_dir / 'old_data'
        if self.new_data_dir is None:
            self.new_data_dir = self.out_dir / 'new_data'
        if self.compare_dir is None:
            self.compare_dir = self.out_dir / 'comparisons'

        self.old_data_dir.mkdir(parents=True, exist_ok=True)
        self.new_data_dir.mkdir(parents=True, exist_ok=True)
        self.compare_dir.mkdir(parents=True, exist_ok=True)

        if self.retry_status_forcelist is None:
            self.retry_status_forcelist = [429, 500, 502, 503, 504]

        if self.area_bins is None:
            self.area_bins = [0, 20, 30, 40, 50, 60, 70, 80, 90, 100, 1e9]
        if self.area_labels is None:
            self.area_labels = ['<20', '20-30', '30-40', '40-50', '50-60',
                               '60-70', '70-80', '80-90', '90-100', '>100']

        if self.price_bins is None:
            self.price_bins = [0, 4_000_000, 5_000_000, 6_000_000,
                              7_000_000, 8_000_000, 1e12]
        if self.price_labels is None:
            self.price_labels = ['<4M', '4-5M', '5-6M', '6-7M', '7-8M', '>8M']

    def get_old_data_file(self, file_format: str = None) -> Path:
        if file_format:
            candidates = [
                self.root / 'data' / f'data.{file_format}',
                self.root / f'data.{file_format}',
                self.root / 'data' / f'input.{file_format}',
                self.root / f'input.{file_format}',
            ]
            for candidate in candidates:
                if candidate.exists():
                    return candidate
            return candidates[0]

        candidates = [
            self.root / 'data.csv',
            self.root / 'data.xlsx',
            self.root / 'data' / 'data.csv',
            self.root / 'data' / 'data.xlsx',
        ]
        for candidate in candidates:
            if candidate.exists():
                return candidate

        return candidates[0]

    def get_new_data_csv(self) -> Path:
        return self.new_data_dir / f'{self.output_new_sample}.csv'

    def get_new_data_xlsx(self) -> Path:
        return self.new_data_dir / f'{self.output_new_sample}.xlsx'

    def get_comparison_path(self, name: str, fmt: str) -> Path:
        return self.compare_dir / f'{self.output_comparison_prefix}_{name}.{fmt}'


def get_default_config() -> Config:
    return Config()
