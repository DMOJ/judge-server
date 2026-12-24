import os
from typing import List

from dmoj.commands.base_command import Command
from dmoj.error import InvalidCommandException
from dmoj.judgeenv import get_supported_problems
from dmoj.problem import BaseTestCase, BatchedTestCase, Problem, TestCase
from dmoj.utils.ansi import print_ansi


class DumpCommand(Command):
    name = 'dump'
    help = 'Dumps input and output files of a problem, running its generator if needed.'

    def _populate_parser(self) -> None:
        self.arg_parser.add_argument('problem_id', help='id of problem to dump')
        self.arg_parser.add_argument('output_dir', help='directory to write to, must be empty if it exists')

    def execute(self, line: str) -> int:
        args = self.arg_parser.parse_args(line)

        if args.problem_id not in get_supported_problems():
            raise InvalidCommandException(f"unknown problem '{args.problem_id}'")

        # Never overwrite existing files, as they could be the problem's own data.
        try:
            os.makedirs(args.output_dir, exist_ok=True)
            if os.listdir(args.output_dir):
                raise InvalidCommandException(f"output directory '{args.output_dir}' is not empty")
        except OSError as e:
            raise InvalidCommandException(str(e))

        try:
            total = self.dump_problem(args.problem_id, args.output_dir)
        except Exception as e:
            raise InvalidCommandException(f"failed to dump problem '{args.problem_id}': {e}")

        print_ansi(f'Dumped #ansi[{total}](yellow|bold) test case(s) of #ansi[{args.problem_id}](cyan|bold).')
        return 0

    def dump_problem(self, problem_id: str, output_dir: str) -> int:
        # The limits only apply to submissions, which are not run here.
        problem = Problem(problem_id, 0, 0, {})

        # Pretests come before all other cases, but are numbered separately.
        cases = problem.cases()
        pretest_count = len(problem.config.pretest_test_cases or [])
        total = self.dump_cases(cases[:pretest_count], os.path.join(output_dir, 'pretest.'))
        total += self.dump_cases(cases[pretest_count:], os.path.join(output_dir, ''))
        return total

    def dump_cases(self, cases: List[BaseTestCase], prefix: str) -> int:
        total = 0
        for position, case in enumerate(cases, start=1):
            if isinstance(case, BatchedTestCase):
                for batch_position, batched_case in enumerate(case.batched_cases, start=1):
                    assert isinstance(batched_case, TestCase)
                    self.dump_case(batched_case, f'{prefix}{position}.{batch_position:02d}')
                    total += 1
            else:
                assert isinstance(case, TestCase)
                self.dump_case(case, f'{prefix}{position}')
                total += 1

        return total

    def dump_case(self, case: TestCase, path: str) -> None:
        print(f'Writing {path}.in, {path}.out')
        try:
            with open(f'{path}.in', 'wb') as f:
                f.write(case.input_data())
            with open(f'{path}.out', 'wb') as f:
                f.write(case.output_data())
        finally:
            case.free_data()
