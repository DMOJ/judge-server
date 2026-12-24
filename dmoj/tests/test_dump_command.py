import os
import tempfile
import unittest
import zipfile
from unittest import mock

from dmoj.commands.dump import DumpCommand
from dmoj.error import InternalError, InvalidCommandException
from dmoj.problem import BatchedTestCase, Problem

INIT_YML = """
generator: gen.cpp
test_cases:
- {in: first.txt, out: second.txt, points: 1}
- points: 1
  batched:
  - {generator_args: [1]}
  - {generator_args: [2]}
- {generator_args: [3], points: 1}
"""

PRETESTS_YML = """
pretest_test_cases:
- {generator_args: [4], points: 1}
- points: 1
  batched:
  - {generator_args: [5]}
"""


class DumpCommandTest(unittest.TestCase):
    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.problem_dir = os.path.join(temp_dir.name, 'problem')
        self.output_dir = os.path.join(temp_dir.name, 'output')
        os.mkdir(self.problem_dir)
        self.write_problem_file('init.yml', INIT_YML)
        self.write_problem_file('first.txt', 'first input\n')
        self.write_problem_file('second.txt', 'first output\n')

        self.patch('dmoj.commands.dump.get_supported_problems', return_value=['problem'])
        self.patch('dmoj.problem.get_problem_root', return_value=self.problem_dir)
        self.print = self.patch('builtins.print')
        self.run_generator = self.patch(
            'dmoj.problem.TestCase._run_generator', autospec=True, side_effect=self.fake_generator
        )

        self.command = DumpCommand(mock.Mock())

    def patch(self, target, **kwargs):
        patcher = mock.patch(target, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def write_problem_file(self, name, content):
        with open(os.path.join(self.problem_dir, name), 'w') as f:
            f.write(content)

    @staticmethod
    def fake_generator(case, gen, args=None):
        (arg,) = args
        input_io = mock.Mock()
        input_io.to_bytes.return_value = b'input %d\n' % arg
        case._generated = input_io, b'output %d\n' % arg

    def read_output(self):
        result = {}
        for name in os.listdir(self.output_dir):
            with open(os.path.join(self.output_dir, name), 'rb') as f:
                result[name] = f.read()
        return result

    def test_dump(self):
        self.assertEqual(self.command.execute(['problem', self.output_dir]), 0)
        self.assertEqual(
            self.read_output(),
            {
                '1.in': b'first input\n',
                '1.out': b'first output\n',
                '2.01.in': b'input 1\n',
                '2.01.out': b'output 1\n',
                '2.02.in': b'input 2\n',
                '2.02.out': b'output 2\n',
                '3.in': b'input 3\n',
                '3.out': b'output 3\n',
            },
        )
        self.assertEqual(self.run_generator.call_count, 3)

    def test_dump_pretests(self):
        self.write_problem_file('init.yml', INIT_YML + PRETESTS_YML)
        self.assertEqual(self.command.execute(['problem', self.output_dir]), 0)
        dumped = self.read_output()
        self.assertEqual(
            {name: content for name, content in dumped.items() if name.startswith('pretest')},
            {
                'pretest.1.in': b'input 4\n',
                'pretest.1.out': b'output 4\n',
                'pretest.2.01.in': b'input 5\n',
                'pretest.2.01.out': b'output 5\n',
            },
        )
        # Pretests must not shift the numbering of the other cases.
        self.assertEqual(dumped['1.in'], b'first input\n')
        self.assertEqual(dumped['2.01.in'], b'input 1\n')
        self.assertEqual(dumped['3.in'], b'input 3\n')
        self.assertEqual(len(dumped), 12)

    def test_dump_works_as_archive(self):
        self.command.execute(['problem', self.output_dir])
        dumped = self.read_output()

        # Without a `test_cases` node, the judge guesses cases from the names of files in the archive.
        with zipfile.ZipFile(os.path.join(self.problem_dir, 'data.zip'), 'w') as archive:
            for name, content in dumped.items():
                archive.writestr(name, content)
        self.write_problem_file('init.yml', 'archive: data.zip')

        single, batch, last = Problem('problem', 0, 0, {}).cases()
        self.assertIsInstance(batch, BatchedTestCase)
        first, second = batch.batched_cases
        for name, case in [('1', single), ('2.01', first), ('2.02', second), ('3', last)]:
            with self.subTest(name=name):
                self.assertEqual(case.input_data(), dumped[f'{name}.in'])
                self.assertEqual(case.output_data(), dumped[f'{name}.out'])

    def test_generator_failure(self):
        self.run_generator.side_effect = InternalError('generator timed out')
        with self.assertRaises(InvalidCommandException) as cm:
            self.command.execute(['problem', self.output_dir])
        self.assertIn('generator timed out', cm.exception.message)

    def test_unknown_problem(self):
        with self.assertRaises(InvalidCommandException) as cm:
            self.command.execute(['missing', self.output_dir])
        self.assertIn('unknown problem', cm.exception.message)
        self.assertFalse(os.path.exists(self.output_dir))

    def test_does_not_overwrite_files(self):
        with self.assertRaises(InvalidCommandException) as cm:
            self.command.execute(['problem', self.problem_dir])
        self.assertIn('is not empty', cm.exception.message)
        self.run_generator.assert_not_called()
